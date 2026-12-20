"""Overlay measured solver diagnostics on frames rendered from a new run.

Normal forces are active-set estimates, not sensor readings. The nearest-node
gap is not an exact surface distance or penetration test.
"""
import argparse
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.spatial import cKDTree


def card_triangles(faces):
    faces = np.asarray(faces)
    inside = np.all(faces < 5670, axis=1) & np.all(faces >= 0, axis=1)
    triangles = faces[inside]
    if len(triangles) != 54 * 168 or np.any(triangles // 105 != (triangles[:, :1] // 105)):
        raise ValueError("Expected 54 cards with 105 nodes and 168 triangles each")
    return triangles


def strain_reference(x, triangles):
    x = np.asarray(x, dtype=np.float64)
    a, b = x[triangles[:, 1]] - x[triangles[:, 0]], x[triangles[:, 2]] - x[triangles[:, 0]]
    g00, g01, g11 = (np.einsum("ij,ij->i", v, w) for v, w in ((a, a), (a, b), (b, b)))
    det = g00 * g11 - g01 * g01
    if np.any(det <= 1e-24):
        raise ValueError("Degenerate rest triangles")
    return g00, g01, g11, det


def max_principal_strain(x, triangles, reference):
    """Maximum absolute principal stretch minus one, relative to saved x_0."""
    x = np.asarray(x, dtype=np.float64)
    a, b = x[triangles[:, 1]] - x[triangles[:, 0]], x[triangles[:, 2]] - x[triangles[:, 0]]
    a00, a01, a11 = (np.einsum("ij,ij->i", v, w) for v, w in ((a, a), (a, b), (b, b)))
    g00, g01, g11, det0 = reference
    tr = (g11 * a00 - 2 * g01 * a01 + g00 * a11) / det0
    det = np.maximum((a00 * a11 - a01 * a01) / det0, 0)
    discriminant = np.sqrt(np.maximum(tr * tr - 4 * det, 0))
    largest = np.sqrt(np.maximum((tr + discriminant) / 2, 0)) - 1
    smallest = np.sqrt(np.maximum((tr - discriminant) / 2, 0)) - 1
    return float(max(np.max(np.abs(largest)), np.max(np.abs(smallest))))


def closest_card_nodes(cards):
    """Global nearest pair of vertices on different cards; upper bound on surface distance."""
    cards = np.asarray(cards[:5670], dtype=np.float64)
    tree = cKDTree(cards)
    distances, neighbours = tree.query(cards, k=106, workers=-1)
    different = (neighbours // 105) != (np.arange(5670)[:, None] // 105)
    candidates = np.where(different, distances, np.inf)
    flat = int(np.argmin(candidates))
    vertex, rank = np.unravel_index(flat, candidates.shape)
    return float(candidates[vertex, rank]), (int(vertex), int(neighbours[vertex, rank]))


def boundary_nodes(triangles):
    edges = np.sort(np.concatenate((triangles[:, [0, 1]], triangles[:, [1, 2]], triangles[:, [2, 0]])), axis=1)
    unique, counts = np.unique(edges, axis=0, return_counts=True)
    return np.unique(unique[counts == 1])


def min_bend_radius_mm(x):
    """Smallest circumradius of consecutive card-row nodes, in millimeters."""
    rows = np.asarray(x[:5670], dtype=np.float64).reshape(54, 7, 15, 3)
    p0, p1, p2 = rows[:, :, :-2], rows[:, :, 1:-1], rows[:, :, 2:]
    ab, bc, ac = p1 - p0, p2 - p1, p2 - p0
    a, b, c = (np.linalg.norm(v, axis=-1) for v in (ab, bc, ac))
    cross = np.linalg.norm(np.cross(ab, ac), axis=-1)
    valid = cross > np.maximum(a * c, 1e-30) * 1e-7
    radii = np.full_like(cross, np.inf)
    radii[valid] = (a[valid] * b[valid] * c[valid]) / (2 * cross[valid])
    value = float(radii.min() * 1000)
    # Extremely large radii are dominated by float32 noise in an almost flat row.
    return value if np.isfinite(value) and value < 1e6 else None


def read_stats(path):
    with path.open(newline="") as stream:
        return {int(row["frame"]) + 1: row for row in csv.DictReader(stream)}


def measure(run, steps):
    cfg = json.loads((run.parent / "modified.json").read_text())
    dt = float(cfg["simulation"]["dt"])
    faces = card_triangles(np.load(run / "surface_faces.npy"))
    rest = np.load(run / "x_0.npy")
    ref = strain_reference(rest, faces)
    edges = boundary_nodes(faces)
    stats = read_stats(run / "stats.csv")
    rows = []
    for step in steps:
        x = np.load(run / f"x_{step}.npy")
        nearest, pair = closest_card_nodes(x)
        forcefile = run / f"normal_force_{step}.npy"
        magnitude = np.linalg.norm(np.load(forcefile)[:5670], axis=1) if forcefile.exists() else None
        prev = step - int(cfg["simulation"]["save_every"])
        previous = run / f"x_{prev}.npy"
        speed = None
        if prev >= 0 and previous.exists():
            old = np.load(previous)
            speed = float(np.linalg.norm(x[edges] - old[edges], axis=1).max() / ((step - prev) * dt))
        row = stats.get(step)
        contacts = sum(int(row[k]) for k in ("pairs_pt", "pairs_ee", "pairs_ph")) if row else None
        rows.append({"step": step, "seconds": step * dt, "closest_vertex_mm": nearest * 1000,
                     "closest_pair": pair, "max_principal_strain_percent": max_principal_strain(x, faces, ref) * 100,
                     "min_bend_radius_mm": min_bend_radius_mm(x),
                     "fastest_edge_m_s": speed, "normal_node_sum_N": float(magnitude.sum()) if magnitude is not None else None,
                     "normal_node_max_N": float(magnitude.max()) if magnitude is not None else None,
                     "nodes_ge_002N": int(np.count_nonzero(magnitude >= 0.02)) if magnitude is not None else None,
                     "solver_step_ms": float(row["time_ms"]) if row else None,
                     "active_pairs_all_objects": contacts})
    return rows


def font(size, bold=False):
    candidates = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
                  "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def annotate(frame_path, out_path, row, rows, x):
    image = Image.open(frame_path).convert("RGBA")
    w, h = image.size
    scale = w / 1280
    layer = Image.new("RGBA", image.size)
    draw = ImageDraw.Draw(layer)
    def xy(xy_): return tuple(int(v * scale) for v in xy_)
    regular, small, title = font(int(19 * scale)), font(int(14 * scale)), font(int(21 * scale), True)
    white, teal = (244, 250, 249, 255), (75, 222, 224, 255)
    draw.rounded_rectangle(xy((870, 20, 1260, 325)), radius=int(12*scale), fill=(3, 17, 22, 215))
    draw.text(xy((890, 34)), "CARD CONTACT  ·  NORMAL", font=title, fill=white)
    def fmt(value, suffix="", digits=2): return "—" if value is None else f"{value:.{digits}f}{suffix}"
    values = [("Simulated time", fmt(row["seconds"], " s")),
              ("Active pairs (all objects)", "—" if row["active_pairs_all_objects"] is None else str(row["active_pairs_all_objects"])),
              ("Max normal / node", fmt(row["normal_node_max_N"], " N")),
              ("Sum |node normals|", fmt(row["normal_node_sum_N"], " N")),
              ("Nodes at least 0.02 N", "—" if row["nodes_ge_002N"] is None else str(row["nodes_ge_002N"])),
              ("Max membrane strain*", fmt(row["max_principal_strain_percent"], " %", 3)),
              ("Tightest bend radius*", fmt(row["min_bend_radius_mm"], " mm", 1)),
              ("Fastest edge node*", fmt(row["fastest_edge_m_s"], " m/s", 3)),
              ("Solver step time", fmt(row["solver_step_ms"], " ms", 1)),
              ("Penetration depth", "not measured")]
    for i, (label, value) in enumerate(values):
        y = 69 + i * 23
        draw.text(xy((890, y)), label, font=regular, fill=white)
        draw.text(xy((1240, y)), value, font=regular, fill=teal, anchor="ra")

    draw.rounded_rectangle(xy((20, 510, 470, 700)), radius=int(12*scale), fill=(3, 17, 22, 215))
    draw.text(xy((37, 521)), "54 CARDS · SIDE VIEW", font=title, fill=white)
    cards = x[:5670].reshape(54, 105, 3)[:, 45:60, :]
    minx, maxx = cards[:, :, 0].min(), cards[:, :, 0].max()
    minz, maxz = cards[:, :, 2].min(), cards[:, :, 2].max()
    spanx, spanz = max(maxx-minx, 1e-6), max(maxz-minz, 1e-6)
    for i, card in enumerate(cards):
        pts = [xy((45 + (v[0]-minx)/spanx*390, 677 - (v[2]-minz)/spanz*115)) for v in card]
        draw.line(pts, fill=(85, 190, 255, 180) if i < 27 else (255, 175, 100, 180), width=max(1, int(scale)))

    draw.rounded_rectangle(xy((810, 510, 1260, 700)), radius=int(12*scale), fill=(3, 17, 22, 215))
    draw.text(xy((830, 521)), "NEAREST CARD NODES*", font=title, fill=white)
    draw.text(xy((1240, 523)), fmt(row["closest_vertex_mm"], " mm", 3), font=regular, fill=teal, anchor="ra")
    ymax = max(max(item["closest_vertex_mm"] for item in rows), 0.001) * 1.05
    end = max(rows[-1]["seconds"], 0.001)
    pts = [xy((840 + item["seconds"]/end*390, 675-min(item["closest_vertex_mm"]/ymax, 1)*105))
           for item in rows if item["step"] <= row["step"]]
    if len(pts) > 1:
        draw.line(pts, fill=teal, width=max(1, int(2*scale)))
    if pts:
        x0, y0 = pts[-1]; radius = max(2, int(4*scale)); draw.ellipse((x0-radius, y0-radius, x0+radius, y0+radius), fill=white)
    draw.text(xy((830, 680)), "*Approximation; not an intersection test", font=small, fill=white)
    draw.rounded_rectangle(xy((20, 20, 365, 78)), radius=int(10*scale), fill=(3, 17, 22, 215))
    draw.text(xy((36, 26)), "NORMAL REACTION ESTIMATE", font=small, fill=white)
    palette = [(2, 6, 71), (0, 128, 179), (77, 217, 89), (255, 166, 8)]
    for i in range(280):
        t = i / 279 * 3
        j = min(int(t), 2); f = t-j
        color = tuple(int(palette[j][c]*(1-f)+palette[j+1][c]*f) for c in range(3)) + (255,)
        draw.line((int((38+i)*scale), int(53*scale), int((38+i)*scale), int(62*scale)), fill=color, width=max(1,int(scale)))
    draw.text(xy((36, 64)), "≤0.02 N", font=small, fill=white, anchor="la")
    draw.text(xy((345, 64)), "≥3 N", font=small, fill=white, anchor="ra")
    image = Image.alpha_composite(image, layer).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    image.save(out_path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--frames", type=Path, required=True)
    p.add_argument("--output-dir", type=Path, required=True)
    args = p.parse_args()
    files = sorted(args.frames.glob("[0-9][0-9][0-9][0-9].png"))
    if not files:
        raise ValueError("No rendered frame files found")
    steps = [int(f.stem) for f in files]
    rows = measure(args.run, steps)
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "metrics.json").write_text(json.dumps({"metrics": rows, "notes": ["Normal forces are solver estimates and omit tangential friction.", "Vertex gap is an upper bound on surface distance, not a penetration test.", "Strain is principal stretch relative to x_0; bend radius is the circumradius of consecutive card-row nodes; edge speed uses consecutive saved positions."]}, indent=2))
    for i, (file, row) in enumerate(zip(files, rows)):
        annotate(file, args.output_dir / f"{i:04d}.png", row, rows, np.load(args.run / f"x_{row['step']}.npy"))
    print(f"Annotated {len(rows)} frames in {args.output_dir}")


if __name__ == "__main__":
    main()
