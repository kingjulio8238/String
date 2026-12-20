"""Build a portable player from new battery states, telemetry and rendered video."""
import argparse
import json
from pathlib import Path
import numpy as np
from scipy.signal import medfilt


def describe(e):
    k = e['kind']
    if k == 'contact':
        return f"Contact detected after {e['travel_mm']:.1f} mm travel"
    if k == 'pushed':
        return f"{'Spring' if e.get('spring') else 'Not classified as spring'}: {e['comp']:.1f} mm compression, slope {e['k_fit']:.2f} N/mm"
    if k == 'lower_blocked_push':
        return f"Lowering blocked at {e['F_up']:.1f} N: push 1 mm farther into spring"
    if k == 'lower_blocked_yaw':
        return f"Lowering blocked: adjust yaw {e['dyaw']:+.1f} deg"
    if k == 'lower_blocked_lat':
        return f"Lowering blocked: shift laterally {e['dy_mm']:+.1f} mm"
    if k == 'tug':
        return f"Tug: {e['pull']:.2f} N, {'RETAINED' if e['retained'] else 'NOT RETAINED'}"
    if k == 'seat':
        return f"Hand gives way {e['moved_mm']:.2f} mm: post {'felt' if e['post_felt'] else 'not felt'}"
    if k == 'lowered':
        return f"Battery lowered: {'click detected' if e['clicked'] else 'no click detected'}"
    if k == 'end':
        return f"Episode complete: retention check {'passed' if e.get('retained') else 'failed'}"
    return k.replace('_', ' ')


def build(run):
    ep = json.loads((run / 'episode.json').read_text())
    sg = np.load(run / 'signals.npz')
    tr = np.load(run / 'truth.npz')
    t = sg['right_thumb_tip__t']
    force = -(sum(sg[f'right_{f}_tip__force'] - sg[f'free_right_{f}_tip']
                  for f in ('thumb', 'index', 'middle')) - sg['hold_S'])
    force = np.stack([medfilt(force[:, i], 5) for i in range(3)], axis=1)
    left_squeeze = medfilt(sum(abs((sg[f'left_{f}_tip__force'] - sg[f'free_left_{f}_tip'])[:, 0])
                              for f in ('thumb', 'index', 'middle')), 7)
    times = json.loads((run / 'view/frame-times.json').read_text())
    hold = np.load(run / 'hold_tare_t.npy')
    hold_time = float(hold[0]) if len(hold) else float('inf')
    first_phase_frame = min((p[1] for p in ep['phases']), default=0)
    frames = []
    for tm in times:
        i = int(np.argmin(abs(t - tm)))
        j = int(np.argmin(abs(tr['t'] - tm)))
        frame = int(round(tm * ep['fps']))
        phase = next((p[0] for p in ep['phases'] if p[1] <= frame <= p[2]),
                     'initial' if frame < first_phase_frame else 'complete')
        if phase == 'initial':
            stage = 'initial'
        elif phase.startswith(('grasp', 'box_', 'descend', 'still')):
            stage = 'grasp'
        elif phase.startswith(('press', 'seat', 'unload')):
            stage = 'seat'
        elif phase.startswith(('approach', 'backoff', 'backup')):
            stage = 'push'
        elif phase.startswith(('retreat', 'end', 'complete')):
            stage = 'release'
        else:
            stage = phase.split('_')[0]
        frames.append(dict(t=tm, phase=phase, stage=stage, force_valid=tm >= hold_time,
                           axial=float(force[i, 0]), lateral=float(force[i, 1]),
                           upward=float(force[i, 2]), left_squeeze=float(left_squeeze[i]),
                           gap=float(tr['plus_gap'][j]),
                           dz_p=float(tr['dz_p'][j]), dz_m=float(tr['dz_m'][j]),
                           tilt=float(tr['tilt'][j]), lips=float(tr['lip_open'][j]),
                           seated=bool(tr['seated'][j])))
    values = [f[k] for f in frames if f['force_valid'] for k in ('axial', 'upward', 'lateral')]
    plot_range = [float(min(-2, 2*np.floor(min(values, default=-2)/2))),
                  float(max(14, 2*np.ceil(max(values, default=14)/2)))]
    views = [v for v in ('close', 'cut', 'wide') if (run / 'view' / f'{v}.mp4').is_file()]
    data = dict(frames=frames, views=views, baked=(run / 'view/diagnostics.mp4').is_file(),
                plot_range=plot_range, events=ep['events'],
                event_labels=[describe(e) for e in ep['events']], args=ep['args'], result=ep.get('result'),
                receipt=json.loads((run / 'run-receipt.json').read_text()),
                model=dict(nodes=len(np.load(run / 'sim/x_0.npy', mmap_mode='r')),
                           timestep_seconds=ep['dt'], saved_every_steps=ep['save_every'],
                           backend='STRING FEM with existing springs and restart patches'))
    (run / 'view/telemetry.json').write_text(json.dumps(data, indent=2))
    template = Path(__file__).with_name('viewer.html').read_text()
    payload = json.dumps(data).replace('<', r'\u003c')
    html = template.replace('__DATA__', payload)
    (run / 'view/player.html').write_text(html)
    print(run / 'view/player.html')



if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    build(parser.parse_args().run.resolve())
