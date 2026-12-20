"""Create a video player with diagnostics synchronized to simulation time."""
import argparse
import json
import os
from pathlib import Path
from urllib.parse import quote

import numpy as np
from diagnostic_overlay import measure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', type=Path, required=True)
    parser.add_argument('--video', type=Path, required=True)
    parser.add_argument('--frames', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--fps', type=float, default=25.0)
    args = parser.parse_args()
    steps = [int(p.stem) for p in sorted(args.frames.glob('[0-9][0-9][0-9][0-9].png'))]
    if not steps or not args.video.exists():
        raise ValueError('Rendered frames and encoded video are required')
    rows = measure(args.run, steps)
    for row in rows:
        x = np.load(args.run / f'x_{row["step"]}.npy')[:5670].reshape(54, 105, 3)
        row['sections'] = np.round(x[:, 45:60, :][:, :, [0, 2]], 6).tolist()
    receipt = json.loads((args.run / 'run.json').read_text())
    source = quote(os.path.relpath(args.video.resolve(), args.output.parent.resolve()))
    html = TEMPLATE.replace('__SOURCE__', source).replace('__DATA__', json.dumps({'samples': rows, 'run': receipt, 'fps': args.fps}).replace('</', '<\\/'))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(html)
    print(f'Viewer: {args.output}; {len(rows)} timed diagnostic samples')


TEMPLATE = '''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>STRING · Synchronized card diagnostics</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#0a1115;color:#e9f3f3;font:15px/1.45 system-ui}main{max-width:1500px;margin:auto;padding:20px}header,.controls{display:flex;align-items:center;gap:14px;justify-content:space-between;flex-wrap:wrap}h1{font-size:25px;margin:0}p{color:#a9c1c5}button,select{background:#172b32;color:#e9f3f3;border:1px solid #3d5a63;border-radius:6px;padding:8px;font:inherit;cursor:pointer}.stage{position:relative;margin-top:15px;background:black;aspect-ratio:16/9;border-radius:12px;overflow:hidden}.stage video{width:100%;height:100%;object-fit:contain}.hud{position:absolute;background:#031419db;border:1px solid #52747766;border-radius:10px;padding:12px;font-size:clamp(10px,1.1vw,17px);backdrop-filter:blur(4px);pointer-events:none}.metrics{right:1.5%;top:2%;width:31%}.metrics h2{margin:0 0 8px;font-size:1em}.row{display:flex;justify-content:space-between;gap:5px;margin-top:4px}.value{font-variant-numeric:tabular-nums;color:#56e2e5;white-space:nowrap}.legend{left:1.5%;top:2%;width:26%;font-size:clamp(9px,1vw,15px)}.gradient{height:9px;margin:7px 0 3px;background:linear-gradient(90deg,#061447,#0080b3,#4dd959,#ffa608)}.ends{display:flex;justify-content:space-between}.section{left:1.5%;bottom:2%;width:35%;height:25%}.gap{right:1.5%;bottom:2%;width:35%;height:25%}.hud canvas{width:100%;height:75%;display:block}small{color:#a9c1c5}.controls{margin:12px 0;justify-content:flex-start}#scrub{flex:1;min-width:160px;accent-color:#56e2e5}.note{max-width:1000px;font-size:14px}details{border-top:1px solid #28444d;padding-top:12px}summary{cursor:pointer}a{color:#56e2e5}#stage:fullscreen{width:100vw;height:100vh;border-radius:0}#status{font-size:13px;color:#a9c1c5}
</style><main><header><h1>Cards · simulation diagnostics</h1><span id="status"></span></header>
<div class="stage" id="stage"><video id="video" src="__SOURCE__" playsinline preload="metadata"></video>
<div class="hud legend">ESTIMATED NORMAL CONTACT FORCE<div class="gradient"></div><div class="ends"><span>≤0.02 N</span><span>≥3 N</span></div></div>
<div class="hud metrics"><h2>54 CARDS · CONTACT & DEFORMATION</h2><div id="metrics"></div></div>
<div class="hud section">SIDE VIEW · ALL 54 CARDS<canvas id="section"></canvas></div>
<div class="hud gap"><div class="row"><span>NEAREST CARD NODES*</span><span class="value" id="gapValue"></span></div><canvas id="gapPlot"></canvas></div></div>
<div class="controls"><button id="play">Play</button><button id="back" aria-label="Previous sample">−1</button><button id="next" aria-label="Next sample">+1</button><input id="scrub" type="range" min="0" max="1" step="0.001" value="0" aria-label="Simulation time"><span id="clock"></span><label>Playback <select id="speed"><option value="0.25">0.25×</option><option value="0.5" selected>0.5×</option><option value="1">1×</option></select></label><button id="full">Fullscreen</button></div>
<p class="note">Readouts update with playback and scrubbing. Force colors show the solver’s estimated normal reaction; tangential friction is excluded. *Spacing is a vertex-distance proxy. Strain and bend radius are derived from the saved card mesh. Penetration is not measured by this export.</p>
<details><summary>Inputs and what the run establishes</summary><p id="inputs"></p><p>The hands follow recorded motion. Completion means the requested simulation steps ran; it does not certify a successful shuffle or real-world accuracy. Playback speed controls viewing only.</p></details></main>
<script>
const data=__DATA__,rows=data.samples,$=id=>document.getElementById(id),v=$('video');let selected=-1;
const fmt=(n,unit='',digits=2)=>n===null?'—':Number(n).toFixed(digits)+unit;
function canvas(id){const el=$(id),box=el.getBoundingClientRect(),dpr=window.devicePixelRatio||1;el.width=Math.max(1,box.width*dpr);el.height=Math.max(1,box.height*dpr);const c=el.getContext('2d');c.scale(dpr,dpr);return [c,box.width,box.height]}
function redraw(r){const [c,w,h]=canvas('section'),pts=r.sections.flat(),xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]),loX=Math.min(...xs),hiX=Math.max(...xs),loY=Math.min(...ys),hiY=Math.max(...ys);r.sections.forEach((line,i)=>{c.strokeStyle=i<27?'#65c7ff':'#ffb366';c.lineWidth=1;c.beginPath();line.forEach((p,j)=>{const x=8+(p[0]-loX)/Math.max(hiX-loX,1e-6)*(w-16),y=h-8-(p[1]-loY)/Math.max(hiY-loY,1e-6)*(h-16);j?c.lineTo(x,y):c.moveTo(x,y)});c.stroke()});const [g,gW,gH]=canvas('gapPlot'),end=rows.at(-1).seconds,ymax=Math.max(...rows.map(r=>r.closest_vertex_mm),.001)*1.1;g.strokeStyle='#31505a';g.beginPath();g.moveTo(7,gH-8);g.lineTo(gW-7,gH-8);g.stroke();g.strokeStyle='#56e2e5';g.lineWidth=2;g.beginPath();let n=0;rows.filter(q=>q.step<=r.step).forEach(q=>{const x=7+q.seconds/end*(gW-14),y=gH-8-q.closest_vertex_mm/ymax*(gH-18);n++?g.lineTo(x,y):g.moveTo(x,y)});g.stroke()}
function update(force=false){let i=Math.min(rows.length-1,Math.max(0,Math.floor(v.currentTime*data.fps+0.0001)));$('scrub').value=v.duration?v.currentTime/v.duration:0;$('clock').textContent=fmt(rows[i].seconds,' s')+' / '+fmt(rows.at(-1).seconds,' s');if(i===selected&&!force)return;selected=i;const r=rows[i],entries=[['Simulated time / step',fmt(r.seconds,' s')+' / '+r.step],['Active contact pairs',r.active_pairs_all_objects??'—'],['Max normal load / node',fmt(r.normal_node_max_N,' N')],['Sum |nodal normal loads|',fmt(r.normal_node_sum_N,' N')],['Nodes ≥0.02 N',r.nodes_ge_002N??'—'],['Max membrane strain*',fmt(r.max_principal_strain_percent,' %',3)],['Tightest bend radius*',fmt(r.min_bend_radius_mm,' mm',1)],['Fastest edge node*',fmt(r.fastest_edge_m_s,' m/s',3)],['Solver step time',fmt(r.solver_step_ms,' ms',1)],['Penetration depth','not measured']];$('metrics').innerHTML=entries.map(([k,n])=>'<div class="row"><span>'+k+'</span><span class="value">'+n+'</span></div>').join('');$('gapValue').textContent=fmt(r.closest_vertex_mm,' mm',3);redraw(r)}
v.onclick=()=>v.paused?v.play():v.pause();v.playbackRate=.5;v.onloadedmetadata=()=>update(true);v.ontimeupdate=()=>update();v.onplay=()=>$('play').textContent='Pause';v.onpause=()=>$('play').textContent='Play';$('play').onclick=()=>v.paused?v.play():v.pause();$('scrub').oninput=e=>{v.currentTime=Number(e.target.value)*(v.duration||rows.at(-1).seconds);update(true)};$('speed').onchange=e=>v.playbackRate=Number(e.target.value);$('back').onclick=()=>{v.pause();v.currentTime=Math.max(0,selected-1)/data.fps;update(true)};$('next').onclick=()=>{v.pause();v.currentTime=Math.min(rows.length-1,selected+1)/data.fps;update(true)};$('full').onclick=()=>$('stage').requestFullscreen();window.onresize=()=>update(true);$('status').textContent='friction '+data.run.friction+' · '+data.run.requested_steps+' requested solver steps';$('inputs').textContent='Input: 54 deformable cards; card friction '+data.run.friction+'; recorded hand motion; source '+data.run.revision.slice(0,8)+'.';if(v.requestVideoFrameCallback){function tick(){update();v.requestVideoFrameCallback(tick)}v.requestVideoFrameCallback(tick)}update(true);
</script></html>'''


if __name__ == '__main__':
    main()
