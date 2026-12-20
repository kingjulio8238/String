"""Build a self-contained, interactive report from two recorded solver runs."""
import argparse
import csv
import html
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

import numpy as np


def load_run(path):
    metadata = json.loads((path / "run.json").read_text())
    with (path / "stats.csv").open(newline="") as stream:
        stats = {int(row["frame"]) + 1: row for row in csv.DictReader(stream)}
    positions = {}
    for file in path.glob("x_*.npy"):
        match = re.fullmatch(r"x_(\d+)\.npy", file.name)
        if match:
            positions[int(match.group(1))] = file
    return metadata, stats, positions


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path, help="directory containing baseline/ and modified/")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    base, base_stats, base_files = load_run(args.run / "baseline")
    mod, mod_stats, mod_files = load_run(args.run / "modified")
    cfg = json.loads((args.run / "baseline.json").read_text())
    count = sum(body["name"].startswith("card_") for body in cfg["bodies"])
    if count != 54:
        raise ValueError("Expected the pinned 54-card mesh with 105 vertices per card")
    rows = []
    for step in sorted(base_files.keys() & mod_files.keys()):
        a, b = np.load(base_files[step]), np.load(mod_files[step])
        if a.shape != b.shape or a.ndim != 2 or a.shape[1] != 3 or a.shape[0] < 54 * 105:
            raise ValueError(f"Invalid or mismatched position arrays at step {step}")
        diff = np.linalg.norm(a[:54 * 105] - b[:54 * 105], axis=1) * 1000
        if not np.isfinite(diff).all():
            raise ValueError(f"Non-finite card positions at step {step}")
        def contacts(stats):
            row = stats.get(step)
            return sum(int(row[k]) for k in ("pairs_pt", "pairs_ee", "pairs_ph")) if row else None
        rows.append({"step": step, "time_ms": step * cfg["simulation"]["dt"] * 1000,
                     "mean_mm": float(diff.mean()), "max_mm": float(diff.max()),
                     "baseline_pairs": contacts(base_stats), "modified_pairs": contacts(mod_stats)})
    if not rows:
        raise ValueError("No matching recorded position arrays")
    data = {"base": base, "modified": mod, "base_rows": len(base_stats),
            "modified_rows": len(mod_stats), "samples": rows}
    template = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Card experiment</title>
<style>body{font:16px/1.5 system-ui;background:#f4f7f6;color:#152a2a;margin:0}main{max-width:960px;margin:auto;padding:32px 22px}h1{font-size:32px;margin:0}h2{font-size:20px}.muted{color:#536a68}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px}.card,section{background:white;border:1px solid #d8e5e1;border-radius:12px;padding:18px}strong{font-size:24px;color:#00766d}section{margin-top:16px}svg{width:100%;height:auto}input{width:100%;accent-color:#00766d}code{background:#edf4f1;padding:2px 5px;border-radius:4px}small{color:#536a68}</style>
<main><h1>Card friction experiment</h1><p class="muted">Two new STRING solver runs using the same recorded hand motion.</p>
<div class="cards"><div class="card">Baseline friction<br><strong id="base"></strong></div><div class="card">Changed friction<br><strong id="modified"></strong></div><div class="card">Simulated duration<br><strong id="duration"></strong></div><div class="card">Solver steps saved<br><strong id="steps"></strong></div></div>
__VIDEO__
<section><h2>How much did card positions change?</h2><p class="muted">At each saved moment, compare corresponding simulated vertices between the two runs. This is a difference between runs, not an error against reality.</p><svg id="plot" viewBox="0 0 800 245" role="img" aria-label="Largest and average displacement difference between card vertices"></svg><p><input id="slider" type="range" min="0" step="1" aria-label="Choose a saved simulation step"></p><p id="detail"></p><small>Teal = largest vertex difference · blue = mean vertex difference. Positions are in millimeters.</small></section>
<section><h2>What went in and came out?</h2><p><b>Input:</b> 54 deformable cards, recorded hand trajectories and the same material and solver settings; only card-body friction changed. Explicit hand/card and thumb/card friction overrides remain fixed. Other non-overridden pair coefficients can also change.</p><p><b>Output:</b> calculated positions, contact-pair counts and solver statistics. <span id="pairs"></span></p><p><b>Scope:</b> recorded hand motion drives the simulation. No real-world ground truth or comparative simulator benchmark is included; the polished movie and its force overlays are not generated here.</p><p id="status" class="muted"></p></section></main>
<script>const data=__DATA__;const samples=data.samples;const $=id=>document.getElementById(id);const f=x=>Number(x).toFixed(4);$('base').textContent=data.base.friction;$('modified').textContent=data.modified.friction;$('duration').textContent=f(samples.at(-1).time_ms/1000)+' s';$('steps').textContent=data.base_rows+' / '+data.modified_rows;const slider=$('slider');slider.max=samples.length-1;slider.value=slider.max;const svg=$('plot');const maxX=Math.max(samples.at(-1).time_ms,1),maxY=Math.max(...samples.map(s=>s.max_mm),0.000001)*1.1;const X=t=>45+710*t/maxX,Y=v=>205-175*v/maxY;let html='<line x1="45" y1="205" x2="755" y2="205" stroke="#9aafaa"/><line x1="45" y1="30" x2="45" y2="205" stroke="#9aafaa"/><text x="45" y="18" font-size="12" fill="#536a68">difference (mm)</text><text x="670" y="235" font-size="12" fill="#536a68">time (ms)</text><text x="2" y="36" font-size="12" fill="#536a68">'+f(maxY)+'</text><text x="40" y="225" font-size="12" fill="#536a68">0</text><text x="710" y="225" font-size="12" fill="#536a68">'+f(maxX)+'</text>';for(const [key,color] of [['max_mm','#00877c'],['mean_mm','#536dd2']]){html+='<polyline fill="none" stroke="'+color+'" stroke-width="3" points="'+samples.map(s=>X(s.time_ms)+','+Y(s[key])).join(' ')+'"/>'}html+='<circle id="cursor" r="5" fill="#e85d3f"/>';svg.innerHTML=html;function update(){const s=samples[Number(slider.value)];$('detail').textContent='Step '+s.step+' · '+f(s.time_ms)+' ms · maximum '+f(s.max_mm)+' mm · mean '+f(s.mean_mm)+' mm';$('pairs').textContent=s.baseline_pairs===null?'No contact-pair row for this saved step.':'Active contact pairs at this step: '+s.baseline_pairs+' baseline, '+s.modified_pairs+' changed.';const c=$('cursor');c.setAttribute('cx',X(s.time_ms));c.setAttribute('cy',Y(s.max_mm))}slider.oninput=update;update();const complete=data.base.returncode===0&&data.modified.returncode===0&&data.base_rows===data.base.requested_steps&&data.modified_rows===data.modified.requested_steps;$('status').textContent=(complete?'Both runs completed their requested steps.':'At least one run did not complete all requested steps; inspect the solver logs.')+' Solver completion is not a real-world success test.';</script></html>"""
    args.output.parent.mkdir(parents=True, exist_ok=True)
    video = args.run / "comparison-preview.mp4"
    comparison = video.exists()
    if not comparison:
        video = args.run / "modified-preview.mp4"
    video_section = ""
    if video.exists():
        src = html.escape(quote(os.path.relpath(video.resolve(), args.output.parent.resolve())))
        video_section = ('<section><h2>New simulation' + (': baseline and changed friction' if comparison else ': changed friction') + '</h2>'
                         '<video controls playsinline style="width:100%;border-radius:8px" src="' + src + '"></video>'
                         '<p class="muted">' + ('Left: baseline 0.02. Right: changed input. ' if comparison else '') +
                         'Rendered from sampled simulated positions at 10 frames per second. '
                         'Red and blue identify card stacks, not forces. Hands are collision meshes; lighting is illustrative.</p></section>')
    args.output.write_text(template.replace("__VIDEO__", video_section).replace("__DATA__", json.dumps(data).replace("</", "<\\/")))
    print(f"Report: {args.output}; {len(rows)} matched snapshots")


if __name__ == "__main__":
    main()
