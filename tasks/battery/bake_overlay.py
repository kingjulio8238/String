"""Composite recorded cameras and measured diagnostics into a research film."""
import argparse
import json
from pathlib import Path
import subprocess
import textwrap
from PIL import Image, ImageDraw, ImageFont

INK = (10, 14, 19, 221)
WHITE, MUTED = '#edf0f0', '#aab4bc'
CYAN, AMBER, GREEN, CORAL = '#79d4df', '#efbf7d', '#a5d5bd', '#edac9d'
STAGES = ['grasp', 'transport', 'settle', 'push', 'lower', 'seat', 'tug', 'release']
TITLES = {'initial': 'Initial configuration',
          'grasp': 'Establishing the grasp', 'transport': 'Carrying the battery',
          'settle': 'Finding the groove', 'push': 'Compressing the spring',
          'lower': 'Passing the retention tabs', 'seat': 'Finding the positive-end post',
          'tug': 'Testing retention', 'release': 'Releasing and retreating'}


def font(size, *, serif=False, bold=False):
    if serif:
        names = ['/System/Library/Fonts/Supplemental/Georgia Bold.ttf' if bold else
                 '/System/Library/Fonts/Supplemental/Georgia.ttf',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf' if bold else
                 '/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf']
    else:
        names = ['/System/Library/Fonts/Menlo.ttc',
                 '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf']
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size=size)


def bake(view):
    data = json.loads((view / 'telemetry.json').read_text())
    frames = data['frames']
    dest = view / 'film-overlay'
    dest.mkdir(exist_ok=True)
    small, label, value = font(16), font(22, serif=True), font(27, serif=True, bold=True)
    heading, phasefont = font(40, serif=True), font(27, serif=True)
    end = frames[-1]['t']
    lo, hi = data['plot_range']
    x = lambda t: 1237 + 601*t/max(end, 1e-9)
    y = lambda v: 987-(v-lo)/(hi-lo)*143
    base = Image.new('RGBA', (1920, 1080), (0, 0, 0, 0))
    d = ImageDraw.Draw(base)
    d.rounded_rectangle((1260, 40, 1880, 525), radius=16, fill=INK)
    d.text((1290, 62), 'RECORDED SIMULATION', font=small, fill=MUTED)
    d.line((1290, 102, 1850, 102), fill=(70, 81, 91, 230), width=1)
    for xx, name in [(40, 'Section view'), (600, 'Robot configuration')]:
        d.rounded_rectangle((xx, 720, xx+540, 1054), radius=16, fill=INK)
        d.text((xx+24, 735), name, font=label, fill=WHITE)
        d.rectangle((xx+30, 770, xx+509, 1039), fill=(0, 0, 0, 0))
    d.rounded_rectangle((1180, 740, 1880, 1054), radius=16, fill=INK)
    d.text((1206, 758), 'Contact reactions', font=font(25, serif=True), fill=WHITE)
    for i, (key, name, color) in enumerate([('axial', 'axial', CYAN), ('upward', 'upward', AMBER), ('lateral', 'lateral', GREEN)]):
        xx = 1208+i*194
        d.line((xx, 809, xx+21, 809), fill=color, width=3)
        d.text((xx+30, 798), name, font=small, fill=MUTED)
    for v in range(int(lo), int(hi)+1, 4 if hi-lo > 14 else 2):
        d.line((1235, y(v), 1840, y(v)), fill=(116, 133, 145, 230) if v == 0 else (57, 70, 82, 233), width=1)
        d.text((1223, y(v)), str(v), font=font(14), fill=MUTED, anchor='rm')
    d.text((1208, 827), 'N', font=font(14), fill=MUTED)
    for key, color in [('axial', CYAN), ('upward', AMBER), ('lateral', GREEN)]:
        pts = [(x(f['t']), y(f[key])) for f in frames if f['force_valid']]
        if len(pts) > 1:
            d.line(pts, fill=(95, 115, 126, 205), width=2)
    d.text((1237, 1016), '0', font=font(14), fill=MUTED, anchor='lm')
    d.text((1838, 1016), f'{end:.2f} s', font=font(14), fill=MUTED, anchor='rm')
    d.text((42, 36), 'STRING  /  WORLD', font=font(17), fill=MUTED,
           stroke_width=2, stroke_fill=(10, 14, 19, 100))
    d.text((40, 71), 'Battery insertion', font=heading, fill=WHITE,
           stroke_width=1, stroke_fill=(10, 14, 19, 80))
    d.text((43, 124), 'Contact-guided assembly  ·  YAM + Sharpa  ·  2× AA', font=font(17), fill='#d1d7db',
           stroke_width=1, stroke_fill=(10, 14, 19, 80))
    events = [(i, e) for i, e in enumerate(data['events']) if e['kind'] != 'free_tare']
    for i, f in enumerate(frames):
        im = base.copy()
        d = ImageDraw.Draw(im)
        d.text((1850, 65), f"{f['t']:05.2f} s", font=font(23, serif=True, bold=True), fill=WHITE, anchor='ra')
        rows = [('Axial reaction', f"{f['axial']:+.2f} N" if f['force_valid'] else '—', CYAN),
                ('Upward reaction', f"{f['upward']:+.2f} N" if f['force_valid'] else '—', AMBER),
                ('Lateral reaction', f"{f['lateral']:+.2f} N" if f['force_valid'] else '—', GREEN),
                ('Positive-end height', f"{f['dz_p']:+.2f} mm", WHITE),
                ('Battery tilt', f"{f['tilt']:.1f}°", WHITE),
                ('Gap to positive post', f"{f['gap']:.2f} mm", WHITE),
                ('Left-hand squeeze', f"{f['left_squeeze']:.2f} N", WHITE)]
        for j, (name, val, color) in enumerate(rows):
            yy = 122+j*43
            if j == 3:
                d.line((1290, yy-8, 1850, yy-8), fill=(62, 75, 87, 231), width=1)
            d.text((1290, yy), name, font=label, fill='#c4cbd0')
            d.text((1850, yy-2), val, font=value, fill=color, anchor='ra')
        d.text((1290, 435), f"Tabs {f['lips']:.2f} mm  ·  − end {f['dz_m']:+.2f} mm", font=font(17, serif=True), fill=MUTED)
        status = 'SEATED' if f['seated'] else 'UNSEATED'
        col = GREEN if f['seated'] else (CORAL if f['stage'] in ('seat', 'tug', 'release') else MUTED)
        d.text((1290, 476), 'Geometric check', font=font(18, serif=True), fill=MUTED)
        d.text((1850, 474), status, font=font(19), fill=col, anchor='ra')
        if not f['force_valid']:
            d.text((1237, 889), 'Contact-force tare pending', font=font(18, serif=True), fill=MUTED)
        for key, color in [('axial', CYAN), ('upward', AMBER), ('lateral', GREEN)]:
            past_curve = [(x(p['t']), y(p[key])) for p in frames[:i+1] if p['force_valid']]
            if len(past_curve) > 1:
                d.line(past_curve, fill=color, width=2)
        d.line((x(f['t']), 839, x(f['t']), 995), fill='#f3f4ed', width=1)
        d.ellipse((x(f['t'])-3, 994, x(f['t'])+3, 1000), fill=WHITE)
        past = [(idx, e) for idx, e in events if e['t'] <= f['t']+1e-6]
        d.rounded_rectangle((40, 601, 1140, 700), radius=14, fill=(10, 14, 19, 211))
        n = STAGES.index(f['stage'])+1 if f['stage'] in STAGES else 0
        d.text((64, 616), f"{n:02d}  /  {f['stage'].upper()}", font=font(15), fill=CYAN)
        title = 'Correcting contact' if f['phase'] in ('backup', 'backoff') else TITLES.get(f['stage'], f['phase'])
        d.text((64, 646), title, font=phasefont, fill=WHITE)
        if past:
            idx, event = past[-1]
            lines = textwrap.wrap(data['event_labels'][idx], width=58)
            d.multiline_text((602, 623), '\n'.join(lines[:2]), font=font(17, serif=True), fill='#c1cbd1', spacing=7)
        tug = next((e for _, e in past if e['kind'] == 'tug'), None)
        if tug:
            d.rounded_rectangle((42, 164, 592, 208), radius=10, fill=(49, 27, 26, 224))
            d.text((60, 175), f"Tug {'passed' if tug['retained'] else 'failed'}  ·  {tug['pull']:.2f} N / {data['args']['p_ret']:.2f} N", font=font(19, serif=True), fill=GREEN if tug['retained'] else CORAL)
        im.save(dest / f'{i:05d}.png')
    temporary = view / 'diagnostics.tmp.mp4'
    subprocess.run(['ffmpeg', '-y', '-i', str(view/'close.mp4'), '-i', str(view/'cut.mp4'),
                    '-i', str(view/'wide.mp4'), '-framerate', '25', '-i', str(dest/'%05d.png'),
                    '-filter_complex', '[0:v]scale=1920:1080[a];[1:v]scale=480:270[b];'
                    '[2:v]scale=480:270[c];[a][b]overlay=70:770[d];[d][c]overlay=630:770[e];'
                    '[e][3:v]overlay=0:0:shortest=1[out]', '-map', '[out]', '-an', '-c:v', 'libx264',
                    '-crf', '18', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(temporary)], check=True)
    temporary.replace(view/'diagnostics.mp4')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(view/'diagnostics.mp4'),
                    '-frames:v', '1', str(view/'poster.png')], check=True)
    print(view/'diagnostics.mp4')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('view', type=Path)
    bake(p.parse_args().view.resolve())
