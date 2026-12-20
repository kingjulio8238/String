"""Execute the battery insertion policy from its initial state on Modal."""
from pathlib import Path
import sys
import modal

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'shuffle'))
from modal_experiment import image, REVISION

app = modal.App('string-battery-insertion')
volume = modal.Volume.from_name('string-battery-runs', create_if_missing=True)


def prepare():
    import os
    import subprocess
    from pathlib import Path

    root = Path('/opt/string')
    fem = root / 'String_World/FEM'
    subprocess.run(['git', 'sparse-checkout', 'set', 'String_World', 'Rendering', 'tasks'], cwd=root, check=True)
    for name in ('springs.diff', 'buckle_patched.diff'):
        with (fem / 'extensions/bimanual/patches' / name).open() as patch:
            subprocess.run(['patch', '-p1', '--batch', '--forward'], cwd=fem, stdin=patch, check=True)
    subprocess.run(['cmake', '--preset', 'release', '-DCMAKE_CUDA_ARCHITECTURES=90', '-DCUDA_ARCHS=--generate-code=arch=compute_90,code=sm_90'], cwd=fem, check=True)
    subprocess.run(['cmake', '--build', '--preset', 'release', '--parallel', '2'], cwd=fem, check=True)
    env = {**os.environ, 'SW_OUT': '/tmp/battery-preflight', 'SW_SPRING_SRC': str(fem),
           'SW_CS_RUN_PATCHED': str(fem / 'build/release/cs_run'), 'CUDA_VISIBLE_DEVICES': ''}
    subprocess.run(['python', '-B', str(root / 'tasks/battery/run_bat.py'), 'preflight', '--solver', 'cs_run_patched', '--dry'], cwd=root, env=env, check=True)


battery_image = (image.apt_install('patch')
    .pip_install('numpy==2.4.6', 'scipy>=1.11,<2', 'warp-lang==1.17.0', 'newton==1.6.0', 'Pillow', 'trimesh', 'rtree')
    .run_function(prepare, cpu=4, memory=16384, timeout=3600))


@app.function(image=battery_image, gpu='H200', cpu=4, memory=16384, timeout=5400, volumes={'/runs': volume})
def run_episode(name: str) -> bytes:
    import io
    import json
    import os
    import re
    import signal
    import subprocess
    import time
    import zipfile
    from pathlib import Path

    if not re.fullmatch(r'[a-zA-Z0-9_-]+', name):
        raise ValueError('Use a simple run name')
    root = Path('/opt/string')
    fem = root / 'String_World/FEM'
    run = Path('/runs/battery/runs') / name
    if run.exists():
        raise FileExistsError(str(run))
    run.mkdir(parents=True)
    env = {**os.environ, 'SW_OUT': '/runs', 'SW_SPRING_SRC': str(fem),
           'SW_CS_RUN_PATCHED': str(fem / 'build/release/cs_run'), 'CUDA_VISIBLE_DEVICES': '0'}
    command = ['python', '-u', '-B', str(root / 'tasks/battery/run_bat.py'), name, '--solver', 'cs_run_patched',
               '--off', '-2', '1', '--yaw', '1', '--k-scale', '1.2', '--bat-dx', '4']
    started = time.monotonic()
    with (run / 'episode.log').open('w') as log:
        process = subprocess.Popen(command, cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT,
                                   start_new_session=True)
        while process.poll() is None:
            if time.monotonic() - started > 4800:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                break
            time.sleep(20)
            volume.commit()
            lines = (run / 'episode.log').read_text(errors='replace').splitlines()
            print('\n'.join(lines[-3:]), flush=True)
    analysis_code = None
    if process.returncode == 0:
        with (run / 'analysis.log').open('w') as log:
            analysis_code = subprocess.run(['python', '-B', str(root / 'tasks/battery/analyze_bat2.py'), name], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT).returncode
    (run / 'run-receipt.json').write_text(json.dumps({'revision': REVISION, 'returncode': process.returncode,
        'analysis_returncode': analysis_code, 'wall_seconds': time.monotonic() - started,
        'command': command, 'simulation_only': True}, indent=2))
    volume.commit()
    bundle = io.BytesIO()
    last_state = max((run / 'sim').glob('x_*.npy'),
                     key=lambda p: int(p.stem[2:]), default=None)
    with zipfile.ZipFile(bundle, 'w', zipfile.ZIP_DEFLATED) as archive:
        for path in run.rglob('*'):
            if not path.is_file():
                continue
            # Keep full telemetry in the persistent volume; bring home display states at 10 Hz.
            match = re.fullmatch(r'x_(\d+)\.npy', path.name)
            if match and int(match.group(1)) % 50 and path != last_state:
                continue
            if path.name.startswith(('ckpt_', 'springs_')):
                continue
            archive.write(path, path.relative_to(run))
    return bundle.getvalue()


@app.local_entrypoint()
def main(name: str = 'fresh_s4', out: str = '../string-battery-runs/fresh_s4'):
    import io
    import zipfile
    destination = Path(out).resolve()
    if destination.exists():
        raise FileExistsError(str(destination))
    data = run_episode.remote(name)
    destination.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(destination)
    print(f'Results: {destination}')
