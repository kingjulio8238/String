"""Combine three rendered views and synchronized measured diagnostics."""
import argparse
import json
from pathlib import Path
import subprocess
from PIL import Image, ImageDraw, ImageFont


def bake(view):
    data = json.loads((view / 'telemetry.json').read_text())
    frames = data['frames']
    dest = view / 'overlay'
    dest.mkdir(exist_ok=True)
    def font(size):
        for p in ('/System/Library/Fonts/Menlo.ttc', '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                pass
        return ImageFont.load_default(size=size)
    title, small = font(22), font(17)
    end = frames[-1]['t']
    lo, hi = data['plot_range']
    def x(t): return 55 + 930 * t / max(end, 1e-9)
    def y(v): return 225 - (v-lo) / (hi-lo) * 165
    base = Image.new('RGB', (1920, 300), '#0c1820')
    d = ImageDraw.Draw(base)
    for v in range(int(lo), int(hi)+1, 4 if hi-lo > 28 else 2):
        d.line((45, y(v), 1000, y(v)), fill='#293c48')
        d.text((4, y(v)-9), str(v), font=small, fill='#9eafba')
    for key, color in [('axial', '#65b9ff'), ('upward', '#ffc06a'), ('lateral', '#7cdda6')]:
        pts = [(x(f['t']), y(f[key])) for f in frames if f['force_valid']]
        if len(pts) >= 2:
            d.line(pts, fill=color, width=3)
    d.text((55, 255), 'Axial (blue) / upward (orange) / lateral (green), N', font=small, fill='#bcced9')
    for i, f in enumerate(frames):
        im = base.copy()
        d = ImageDraw.Draw(im)
        d.text((30, 13), f"STRING · battery insertion by feel · {f['t']:.2f} s · {f['phase']}", font=title, fill='white')
        d.line((x(f['t']), 55, x(f['t']), 240), fill='white', width=2)
        if f['force_valid']:
            s = f"Axial {f['axial']:+.2f} N   Up {f['upward']:+.2f} N   Lateral {f['lateral']:+.2f} N"
        else:
            s = 'Environmental force tare pending'
        d.text((1040, 61), s, font=small, fill='#d6e7f0')
        d.text((1040, 92), f"Left squeeze {f['left_squeeze']:.2f} N  |  Tab opening {f['lips']:.2f} mm", font=small, fill='#d6e7f0')
        d.text((1040, 133), f"Measured geometry: {'SEATED' if f['seated'] else 'UNSEATED'}", font=title, fill='#91d5b3')
        d.text((1040, 168), f"+ end height {f['dz_p']:+.2f} mm  |  tilt {f['tilt']:.1f} deg  |  post gap {f['gap']:.2f} mm", font=small, fill='#a9c6bc')
        events = [e for e in data['events'] if e['t'] <= f['t']+1e-6 and e['kind'] != 'free_tare']
        if events:
            e = events[-1]
            d.text((1040, 211), f"{e['t']:.2f} s: {data['event_labels'][data['events'].index(e)]}", font=small, fill='#f1d795')
        d.text((1040, 255), 'Simulation · filtered fingertip spring reactions · pose truth withheld from policy', font=small, fill='#91a9b6')
        im.save(dest / f'{i:05d}.png')
    subprocess.run(['ffmpeg', '-y', '-i', str(view/'close.mp4'), '-i', str(view/'cut.mp4'),
                    '-i', str(view/'wide.mp4'), '-framerate', '25', '-i', str(dest/'%05d.png'),
                    '-filter_complex', '[0:v]pad=1920:1020:0:0[a];[1:v]scale=640:360[b];'
                    '[2:v]scale=640:360[c];[a][b]overlay=1280:0[d];[d][c]overlay=1280:360[e];'
                    '[e][3:v]overlay=0:720:shortest=1[out]', '-map', '[out]', '-an', '-c:v', 'libx264',
                    '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(view/'diagnostics.mp4')], check=True)
    print(view/'diagnostics.mp4')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('view', type=Path)
    bake(p.parse_args().view.resolve())
