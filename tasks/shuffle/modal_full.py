"""Run two complete card experiments concurrently on separate Modal GPUs."""
from pathlib import Path
import modal
from modal_experiment import REVISION, image

app = modal.App("string-cards-full")


@app.function(image=image, gpu="T4", cpu=4, memory=16384, timeout=3600)
def run_case(name: str, friction: float, steps: int) -> bytes:
    import io
    import json
    import subprocess
    import tempfile
    import time
    import zipfile
    from pathlib import Path

    if name not in ("baseline", "modified") or not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("Invalid case, friction or step count")
    fem = Path("/opt/string/String_World/FEM")
    config = json.loads((fem / "app/config/hand_shuffle_phys.json").read_text())
    for body in config["bodies"]:
        if body["name"].startswith("card_"):
            body["friction"] = friction
    config["simulation"].update(save_bgeo=False, save_npy=True, save_every=10)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        (root / name).mkdir()
        cfg_path = root / f"{name}.json"
        cfg_path.write_text(json.dumps(config, indent=2))
        out = root / name
        cmd = [str(fem / "build/release/cs_run"), str(cfg_path), "--frames", str(steps), "--output", str(out)]
        start = time.monotonic()
        with (out / "solver.log").open("w") as log:
            try:
                result = subprocess.run(cmd, cwd=fem, text=True, stdout=log, stderr=subprocess.STDOUT, timeout=3300)
                code = result.returncode
            except subprocess.TimeoutExpired:
                code = None
                log.write("\nTimed out after 3300 seconds.\n")
        (out / "run.json").write_text(json.dumps({"revision": REVISION, "build_patch": "GCC 12: add template disambiguator to two mesh-export casts", "friction": friction, "requested_steps": steps, "returncode": code, "wall_seconds": round(time.monotonic() - start, 2), "scope": "Prescribed hand motion; actual FEM dynamics. Check logs and termination; completion is not proof of a successful shuffle."}, indent=2))
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in root.rglob("*"):
                if item.is_file():
                    archive.write(item, item.relative_to(root))
        return data.getvalue()


@app.local_entrypoint()
def main(friction: float = 0.04, steps: int = 3630, out: str = "../string-card-runs/full"):
    import csv
    import io
    import json
    import zipfile

    destination = Path(out).resolve()
    if destination.exists():
        raise FileExistsError(f"Choose a new output directory: {destination}")
    if not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("friction must be 0..2 and steps must be 1..3630")
    destination.mkdir(parents=True)
    calls = [("baseline", run_case.spawn("baseline", 0.02, steps)),
             ("modified", run_case.spawn("modified", friction, steps))]
    complete = True
    for name, call in calls:
        print(f"Waiting for {name}: {call.object_id}", flush=True)
        with zipfile.ZipFile(io.BytesIO(call.get())) as archive:
            archive.extractall(destination)
        receipt = json.loads((destination / name / "run.json").read_text())
        stats = destination / name / "stats.csv"
        with stats.open(newline="") if stats.exists() else io.StringIO("") as stream:
            rows = sum(1 for _ in csv.DictReader(stream))
        receipt["completed_steps"] = rows
        print(json.dumps(receipt, indent=2), flush=True)
        complete &= receipt["returncode"] == 0 and rows == steps
    print(f"Results: {destination}", flush=True)
    if not complete:
        raise RuntimeError("At least one run was incomplete; inspect its saved solver.log")
