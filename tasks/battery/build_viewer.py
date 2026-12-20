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
    frames = []
    for tm in times:
        i = int(np.argmin(abs(t - tm)))
        j = int(np.argmin(abs(tr['t'] - tm)))
        frame = int(round(tm * ep['fps']))
        phase = next((p[0] for p in ep['phases'] if p[1] <= frame <= p[2]), 'complete')
        if phase.startswith(('grasp', 'box_', 'descend', 'still')):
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
    html = TEMPLATE.replace('__DATA__', json.dumps(data).replace('</', '<\\/'))
    (run / 'view/player.html').write_text(html)
    print(run / 'view/player.html')


TEMPLATE = r'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>STRING · Battery insertion by feel</title><style>
*{box-sizing:border-box}body{margin:0;background:#0b1014;color:#e2eaf0;font:15px system-ui}main{max-width:1600px;margin:auto;padding:24px}h1{font-size:29px;margin:0 0 8px}p{color:#9baebc;line-height:1.5;margin:8px 0 18px}button,select{background:#1c2a34;color:#dce9f1;border:1px solid #344652;padding:8px 14px;border-radius:8px;cursor:pointer}button.active{background:#28574c;border-color:#66d8b7}.toolbar{display:flex;gap:8px;align-items:center;margin:14px 0;flex-wrap:wrap}.stage{padding:12px;background:#17212a;border-radius:8px}.layout{display:grid;grid-template-columns:minmax(0,3fr) minmax(270px,1fr);gap:18px}.screen{position:relative;background:#000;border-radius:12px;overflow:hidden}video{width:100%;display:block}.hud{position:absolute;top:14px;left:14px;background:#09151bd9;border:1px solid #486471;padding:10px 14px;border-radius:8px;pointer-events:none;font:14px ui-monospace,monospace;line-height:1.8}aside{background:#121d25;padding:18px;border-radius:12px}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:10px}.metric{background:#1a2933;border-radius:8px;padding:11px}.metric b{font:23px ui-monospace,monospace;display:block;margin-bottom:5px}.metric small{color:#9fb4c1}#events{height:210px;overflow:auto;font:13px ui-monospace,monospace;line-height:1.6;white-space:pre-wrap}canvas{width:100%;height:180px;background:#111d25;border-radius:10px;margin-top:16px}.legend{font-size:13px;display:flex;gap:16px;margin:8px 0}.stages{display:flex;gap:8px;flex-wrap:wrap;margin:14px 0}.stages span{padding:8px 11px;background:#192630;border-radius:7px;color:#94a9b8}.stages .on{background:#28574c;color:#c5ffea}summary{cursor:pointer}pre{white-space:pre-wrap;font-size:12px;color:#a5bdca}a{color:#80d9bf}@media(max-width:900px){.layout{grid-template-columns:1fr}main{padding:14px}}</style></head>
<body><main><h1>Insert a battery. Feel when it seats.</h1><p>A fresh closed-loop simulation: hold the box, grasp the battery, compress the spring, lower it beneath the tabs, and tug to test retention. Scaled 2× AA geometry. Simulated hardware.</p>
<div class="stage" id="outcome"></div><div class="stages" id="stages"></div><div class="toolbar"><button data-view="close" class="active">Close-up</button><button data-view="cut">Inside the holder</button><button data-view="wide">Whole robot</button><span style="flex:1"></span><label>Speed <select id="speed"><option>.25</option><option selected>.5</option><option>1</option></select>×</label><button id="restart">Restart</button><a id="baked" href="diagnostics.mp4">All views + baked metrics</a></div>
<div class="layout"><section><div class="screen"><video id="video" controls playsinline preload="metadata"></video><div class="hud" id="hud"></div></div><canvas id="chart"></canvas><div class="legend"><span style="color:#65b9ff">● axial resistance</span><span style="color:#ffc06a">● upward reaction</span><span style="color:#7cdda6">● lateral reaction</span></div><p>The cursor and readouts follow the recorded simulation time of the displayed frame. Right-hand readouts sum fingertip spring reactions, subtract the held-battery tare, and use a 50 ms median filter. Left-hand squeeze uses a separate 70 ms median filter.</p></section>
<aside><div class="metrics" id="metrics"></div><p style="margin-top:18px">Controller events</p><div id="events"></div><p>Seating geometry is measured independently after the solve. The controller uses fingertip forces; it does not read these object-pose measurements.</p></aside></div>
<details><summary>Inputs and provenance</summary><p>Input: task geometry and materials, robot model, scripted approach and force-feedback policy. Perturbations: holder −2/+1 mm, yaw 1°, spring stiffness ×1.2, battery axis shift +4 mm. This is a new integration of the existing task, not a physical robot experiment.</p><pre id="provenance"></pre><a href="telemetry.json">Download frame telemetry and event log</a></details></main>
<script>const D=__DATA__,F=D.frames,V=document.querySelector('#video'),C=document.querySelector('#chart'),ctx=C.getContext('2d');
const initial=D.views.includes('close')?'close':D.views[0];if(initial)V.src=initial+'.mp4';document.querySelectorAll('[data-view]').forEach(b=>{b.disabled=!D.views.includes(b.dataset.view);b.style.opacity=b.disabled?'.35':'1';b.classList.toggle('active',b.dataset.view===initial)});document.querySelector('#baked').style.display=D.baked?'':'none';
const tug=D.events.find(e=>e.kind==='tug'),outcome=document.querySelector('#outcome');outcome.textContent=`Controller retention test: ${tug?.retained?'PASSED':'FAILED'}${tug?` (${tug.pull.toFixed(2)} N; threshold ${D.args.p_ret.toFixed(2)} N)`:''}. Final geometric test: ${F.at(-1).seated?'seated':'unseated'}.`;outcome.style.borderLeft='4px solid '+(tug?.retained?'#76dbb5':'#f29283');
const phases=['grasp','transport','settle','push','lower','seat','tug','release'];document.querySelector('#stages').innerHTML=phases.map(p=>`<span data-phase="${p}">${p}</span>`).join(' → ');
document.querySelector('#provenance').textContent=JSON.stringify({inputs:D.args,model:D.model,result:D.result,run:D.receipt},null,2);V.playbackRate=.5;
document.querySelector('#speed').onchange=e=>V.playbackRate=+e.target.value;document.querySelector('#restart').onclick=()=>{V.currentTime=0;V.play()};
document.querySelectorAll('[data-view]').forEach(b=>b.onclick=()=>{const t=V.currentTime,playing=!V.paused;V.src=b.dataset.view+'.mp4';V.onloadedmetadata=()=>{V.currentTime=t;V.playbackRate=+document.querySelector('#speed').value;if(playing)V.play()};document.querySelectorAll('[data-view]').forEach(e=>e.classList.toggle('active',e===b))});
function draw(i){const f=F[i],end=F.at(-1).t;C.width=C.clientWidth*devicePixelRatio;C.height=180*devicePixelRatio;ctx.scale(devicePixelRatio,devicePixelRatio);const w=C.clientWidth,h=180,x=t=>42+(w-56)*t/end,y=v=>153-(v-D.plot_range[0])/(D.plot_range[1]-D.plot_range[0])*125;ctx.font='11px system-ui';ctx.lineWidth=1;for(let n=D.plot_range[0];n<=D.plot_range[1];n+=(D.plot_range[1]-D.plot_range[0]>28?4:2)){ctx.strokeStyle='#293c48';ctx.beginPath();ctx.moveTo(40,y(n));ctx.lineTo(w-10,y(n));ctx.stroke();ctx.fillStyle='#8ca6b7';ctx.fillText(n+' N',5,y(n)+4)}['axial','upward','lateral'].forEach((k,c)=>{ctx.strokeStyle=['#65b9ff','#ffc06a','#7cdda6'][c];ctx.beginPath();F.filter(p=>p.force_valid).forEach((p,j)=>{const a=x(p.t),b=y(p[k]);j?ctx.lineTo(a,b):ctx.moveTo(a,b)});ctx.stroke()});ctx.strokeStyle='#e0ecee';ctx.beginPath();ctx.moveTo(x(f.t),10);ctx.lineTo(x(f.t),160);ctx.stroke();ctx.fillStyle='#e0ecee';ctx.fillText(f.t.toFixed(2)+' s',Math.min(x(f.t)+5,w-55),174)}
let last=-1;function update(meta){const i=Math.min(F.length-1,Math.max(0,Math.round((meta?.mediaTime??V.currentTime)*25)));if(i===last)return;last=i;const f=F[i];document.querySelector('#hud').textContent=`${f.t.toFixed(2)} s  ·  ${f.phase}\n${f.force_valid?`Axial ${f.axial.toFixed(2)} N  |  Up ${f.upward.toFixed(2)} N`:'Force tare pending'}`;document.querySelector('#hud').style.whiteSpace='pre';document.querySelectorAll('[data-phase]').forEach(e=>e.classList.toggle('on',f.stage===e.dataset.phase));document.querySelector('#metrics').innerHTML=[[f.force_valid?f.axial.toFixed(2)+' N':'—','Axial resistance'],[f.force_valid?f.upward.toFixed(2)+' N':'—','Upward reaction'],[f.force_valid?f.lateral.toFixed(2)+' N':'—','Lateral reaction'],[f.left_squeeze.toFixed(2)+' N','Left-hand squeeze'],[f.dz_p.toFixed(2)+' mm','Positive-end height error'],[f.dz_m.toFixed(2)+' mm','Negative-end height error'],[f.gap.toFixed(2)+' mm','Positive-end gap'],[f.tilt.toFixed(1)+'°','Battery tilt'],[f.lips.toFixed(2)+' mm','Tab opening'],[f.seated?'SEATED':'UNSEATED','Measured geometry']].map(([v,l])=>`<div class="metric"><b>${v}</b><small>${l}</small></div>`).join('');const events=D.events.filter(e=>e.kind!=='free_tare'&&e.t<=f.t+1e-6).slice(-10);document.querySelector('#events').textContent=events.map(e=>`${e.t.toFixed(2)} s  ${D.event_labels[D.events.indexOf(e)]}\n${JSON.stringify(Object.fromEntries(Object.entries(e).filter(([k])=>!['t','kind'].includes(k))))}`).join('\n');document.querySelector('#events').scrollTop=1e6;draw(i)}
function frame(now,meta){update(meta);V.requestVideoFrameCallback(frame)}if(V.requestVideoFrameCallback)V.requestVideoFrameCallback(frame);else V.addEventListener('timeupdate',()=>update());V.addEventListener('seeked',()=>{last=-1;update()});addEventListener('resize',()=>{last=-1;update()});update();</script></body></html>'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    build(parser.parse_args().run.resolve())
