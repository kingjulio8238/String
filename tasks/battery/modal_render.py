"""Capture and render a completed battery episode without rerunning its physics."""
from pathlib import Path
import modal
from modal_run import battery_image, volume

app = modal.App('string-battery-viewer')
render_image = (battery_image
    .apt_install('libegl1', 'libgl1', 'libxrender1', 'libxi6', 'libxkbcommon0', 'libsm6', 'ffmpeg')
    .pip_install('bpy==4.5.3', 'imageio', 'imageio-ffmpeg', 'pyglet', 'PyOpenGL', 'matplotlib')
    .pip_install('scikit-image'))
if modal.is_local():
    lab = Path(__file__).resolve().parents[3] / 'string-battery-runs/lab'
    render_image = render_image.add_local_dir(lab, '/lab', copy=True)
    render_image = render_image.add_local_file(
        Path(__file__).resolve().parents[2] / 'Rendering/bimanual/capture.py',
        '/opt/string/Rendering/bimanual/capture.py', copy=True)
    render_image = render_image.add_local_file(
        Path(__file__).resolve().parent / 'render_bat_fix.py',
        '/opt/string/tasks/battery/render_bat_fix.py', copy=True)
    render_image = render_image.add_local_file(
        Path(__file__).resolve().parents[2] / 'Rendering/bimanual/lab_render.py',
        '/opt/string/Rendering/bimanual/lab_render.py', copy=True)


@app.function(image=render_image, cpu=4, memory=16384,
              timeout=7200, volumes={'/runs': volume})
def render(name: str, preview: bool = True) -> bytes:
    import hashlib
    import io
    import json
    import os
    import re
    import shutil
    import subprocess
    import zipfile
    from pathlib import Path

    if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
        raise ValueError('Use a simple run name')
    volume.reload()
    root = Path('/opt/string')
    run = Path('/runs/battery/runs') / name
    if not (run / 'truth.npz').exists():
        raise FileNotFoundError('Episode analysis must finish first')
    cap = run / 'capture'
    dest = run / 'view'
    dest.mkdir(exist_ok=True)
    env = {**os.environ, 'SW_OUT': '/runs', 'PYOPENGL_PLATFORM': 'egl', 'MPLCONFIGDIR': '/tmp/matplotlib'}
    command = ['python', str(root / 'Rendering/bimanual/capture.py'), '--cpu', '--fps', '25',
               '--out', str(cap)]
    command += ['--', str(root / 'tasks/battery/render_bat_fix.py'), '--name', name,
                '--every', '4', '--ss', '1', '--out', str(cap / 'ignored.mp4')]
    signature = hashlib.sha256((root / 'Rendering/bimanual/capture.py').read_bytes()
                               + (root / 'tasks/battery/render_bat_fix.py').read_bytes()).hexdigest()
    stamp = cap / 'source.sha256'
    if not (cap / 'capture.json').is_file() or not stamp.is_file() or stamp.read_text() != signature:
        # Only derived visualization caches are invalidated; solver data stays immutable.
        if cap.exists():
            shutil.rmtree(cap)
        for view in ('close', 'cut', 'wide'):
            if (dest / view).exists():
                shutil.rmtree(dest / view)
            (dest / f'{view}.mp4').unlink(missing_ok=True)
        with (dest / 'capture.log').open('w') as log:
            result = subprocess.run(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
        if result.returncode:
            volume.commit()
            raise RuntimeError((dest / 'capture.log').read_text()[-6000:])
        stamp.write_text(signature)
    times = [json.loads(p.read_text())['t'] for p in sorted((cap / 'frames').glob('f*.json'))]
    if not times:
        raise RuntimeError('Capture produced no frames')
    (dest / 'frame-times.json').write_text(json.dumps(times))
    volume.commit()
    views = ['close'] if preview else ['close', 'cut', 'wide']
    jobs = [render_view.spawn(name, view, preview) for view in views]
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as z:
        for p in [dest / 'frame-times.json', dest / 'capture.log']:
            z.write(p, p.name)
        for job in jobs:
            with zipfile.ZipFile(io.BytesIO(job.get())) as part:
                for entry in part.infolist():
                    z.writestr(entry, part.read(entry))
    return data.getvalue()


@app.function(image=render_image, gpu='L40S', cpu=8, memory=32768,
              timeout=7200, volumes={'/runs': volume})
def render_view(name: str, view: str, preview: bool) -> bytes:
    import io
    import json
    import os
    import re
    import subprocess
    import zipfile
    from pathlib import Path

    if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
        raise ValueError('Use a simple run name')
    preset = {'close': 'battery', 'cut': 'battery_cut', 'wide': 'battery_wide'}[view]
    volume.reload()
    root = Path('/opt/string')
    run = Path('/runs/battery/runs') / name
    dest, cap = run / 'view', run / 'capture'
    times = json.loads((dest / 'frame-times.json').read_text())
    task = json.loads((root / f'tasks/battery/render_presets/{preset}.json').read_text())
    task['robot_materials'] = {'housing': 'Matte black robot coating',
                               'hands': 'Reference brushed silver finger shells'}
    task_path = dest / f'{view}-preset.json'
    task_path.write_text(json.dumps(task, indent=2))
    command = ['python', str(root / 'Rendering/bimanual/lab_render.py'), '--cap', str(cap),
               '--out', str(dest / view), '--task', str(task_path),
               '--lab', '/lab', '--frames', f'0,{len(times)//2},{len(times)-1}' if preview else 'all',
               '--samples', '32', '--width', '1280' if view == 'close' else '960', '--device', 'GPU', '--skip-existing']
    env = {**os.environ, 'SW_OUT': '/runs'}
    with (dest / f'{view}.log').open('w') as log:
        process = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
        while True:
            try:
                process.wait(timeout=15)
                break
            except subprocess.TimeoutExpired:
                count = len(list((dest / view).glob('*.png')))
                print(f'[{view}] {count}/{len(times)} frames saved', flush=True)
    if process.returncode:
        volume.commit()
        raise RuntimeError((dest / f'{view}.log').read_text()[-6000:])
    if not preview:
        if len(list((dest / view).glob('*.png'))) != len(times):
            raise RuntimeError(f'{view}: incomplete image sequence')
        subprocess.run(['ffmpeg', '-y', '-framerate', '25', '-pattern_type', 'glob', '-i',
                        str(dest / view / '*.png'), '-c:v', 'libx264', '-crf', '18', '-pix_fmt',
                        'yuv420p', '-movflags', '+faststart', str(dest / f'{view}.mp4')], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    volume.commit()
    data = io.BytesIO()
    with zipfile.ZipFile(data, 'w', zipfile.ZIP_DEFLATED) as z:
        files = [dest / f'{view}.log'] + (list((dest / view).glob('*.png')) if preview else [dest / f'{view}.mp4'])
        for p in files:
            z.write(p, p.relative_to(dest))
    return data.getvalue()


@app.local_entrypoint()
def main(name: str = 'fresh_s4', preview: bool = True):
    import io
    import zipfile
    out = Path(__file__).resolve().parents[3] / 'string-battery-runs' / name / 'view'
    data = render.remote(name, preview)
    out.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        z.extractall(out)
    print(out)


@app.local_entrypoint()
def build():
    print('Rendering environment built; no GPU function invoked.')
