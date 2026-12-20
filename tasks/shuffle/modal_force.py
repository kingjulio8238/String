"""Export normal-contact diagnostics from the pinned card solver on Modal."""
from pathlib import Path
import modal
from modal_experiment import REVISION, image

app = modal.App("string-cards-force")


def instrument():
    import subprocess

    root = "/opt/string"
    fem = root + "/String_World/FEM"
    subprocess.run(["git", "apply", "--check", "/tmp/string-normal-force.patch"], cwd=root, check=True)
    subprocess.run(["git", "apply", "/tmp/string-normal-force.patch"], cwd=root, check=True)
    subprocess.run(["cmake", "--build", "--preset", "release", "--parallel", "2"], cwd=fem, check=True)


diagnostic_image = (
    image.add_local_file(Path(__file__).with_name("normal_force_diagnostics.patch"),
                         "/tmp/string-normal-force.patch", copy=True)
    .run_function(instrument, cpu=4, memory=16384, timeout=1800)
)


@app.function(image=diagnostic_image, gpu="T4", cpu=4, memory=16384, timeout=3600)
def run_force(friction: float, steps: int) -> bytes:
    import io
    import json
    import subprocess
    import tempfile
    import time
    import zipfile
    from pathlib import Path

    if not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("Invalid friction or step count")
    fem = Path("/opt/string/String_World/FEM")
    config = json.loads((fem / "app/config/hand_shuffle_phys.json").read_text())
    for body in config["bodies"]:
        if body["name"].startswith("card_"):
            body["friction"] = friction
    config["simulation"].update(save_bgeo=False, save_npy=True, save_every=10)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        out = root / "modified"
        out.mkdir()
        cfg = root / "modified.json"
        cfg.write_text(json.dumps(config, indent=2))
        command = [str(fem / "build/release/cs_run"), str(cfg), "--frames", str(steps), "--output", str(out)]
        start = time.monotonic()
        with (out / "solver.log").open("w") as log:
            try:
                result = subprocess.run(command, cwd=fem, text=True, stdout=log, stderr=subprocess.STDOUT, timeout=3300)
                code = result.returncode
            except subprocess.TimeoutExpired:
                code = None
                log.write("\nTimed out after 3300 seconds.\n")
        (out / "run.json").write_text(json.dumps({"revision": REVISION, "friction": friction, "requested_steps": steps,
            "returncode": code, "wall_seconds": round(time.monotonic() - start, 2),
            "diagnostic": "Per-node normal reaction estimate in N from the solver active set at the post-step anchor; excludes tangential friction and contacts absent from the active set. Not a physical sensor measurement."}, indent=2))
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED) as archive:
            for item in root.rglob("*"):
                if item.is_file():
                    archive.write(item, item.relative_to(root))
        return data.getvalue()


@app.local_entrypoint()
def main(friction: float = 0.04, steps: int = 20, out: str = "../string-card-runs/force-test"):
    import csv
    import io
    import json
    import zipfile

    destination = Path(out).resolve()
    if destination.exists():
        raise FileExistsError(f"Choose a new output directory: {destination}")
    if not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("Invalid friction or step count")
    data = run_force.remote(friction, steps)
    destination.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(destination)
    receipt = json.loads((destination / "modified/run.json").read_text())
    stats = destination / "modified/stats.csv"
    with stats.open(newline="") if stats.exists() else io.StringIO("") as stream:
        receipt["completed_steps"] = sum(1 for _ in csv.DictReader(stream))
    print(json.dumps(receipt, indent=2))
    print(f"Results: {destination}")
    if receipt["returncode"] != 0 or receipt["completed_steps"] != steps:
        raise RuntimeError("Run incomplete; inspect the saved solver.log")
