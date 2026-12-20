"""Run a bounded, two-input card-solver experiment on Modal.

This runs the upstream CUDA solver, not the saved-state renderer. Results are
downloaded to a new local directory. The source revision and base config are
pinned so that the input change is auditable.
"""
from pathlib import Path
import modal

REVISION = "60d6515053b95ba771d0bf3a93904011521a087e"
app = modal.App("string-cards-experiment")


def build_solver():
    import os
    import subprocess

    def run(*args, cwd=None):
        subprocess.run(args, cwd=cwd, check=True)

    root = "/opt/string"
    run("git", "init", root)
    run("git", "remote", "add", "origin", "https://github.com/ExcitedButter/String.git", cwd=root)
    run("git", "-c", "protocol.version=2", "fetch", "--depth=1", "--filter=blob:none", "origin", REVISION, cwd=root)
    run("git", "sparse-checkout", "init", "--cone", cwd=root)
    run("git", "sparse-checkout", "set", "String_World/FEM", cwd=root)
    run("git", "checkout", "--detach", "FETCH_HEAD", cwd=root)
    fem = root + "/String_World/FEM"
    # GCC 12 requires this disambiguator in the templated export helper.
    # It changes C++ parsing only, not numerical methods or simulation inputs.
    from pathlib import Path
    source = Path(fem) / "src/io/mesh_io.cpp"
    text = source.read_text()
    if text.count("values.cast<float>()") != 2:
        raise RuntimeError("Unexpected upstream mesh exporter; compatibility patch not applied")
    source.write_text(text.replace("values.cast<float>()", "values.template cast<float>()"))
    os.environ["CC"] = "gcc-12"
    os.environ["CXX"] = "g++-12"
    run("cmake", "--preset", "release", "-DCMAKE_CUDA_ARCHITECTURES=75", "-DCUDA_ARCHS=--generate-code=arch=compute_75,code=sm_75", cwd=fem)
    run("cmake", "--build", "--preset", "release", "--parallel", "2", cwd=fem)


image = (
    modal.Image.from_registry("nvidia/cuda:12.8.1-devel-ubuntu22.04", add_python="3.11")
    .apt_install("git", "build-essential", "gcc-12", "g++-12", "ninja-build", "zlib1g-dev", "ca-certificates")
    .pip_install("cmake>=3.24,<4")
    .run_function(build_solver, cpu=4, memory=16384, timeout=3600)
)


@app.function(image=image, gpu="T4", cpu=4, memory=16384, timeout=1200)
def run_comparison(friction: float, steps: int) -> bytes:
    import io
    import json
    import subprocess
    import tempfile
    import time
    import zipfile
    from pathlib import Path

    if not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("friction must be 0..2 and steps must be 1..3630")
    fem = Path("/opt/string/String_World/FEM")
    base = json.loads((fem / "app/config/hand_shuffle_phys.json").read_text())
    with tempfile.TemporaryDirectory() as temporary:
        root = Path(temporary)
        for name, mu in (("baseline", 0.02), ("modified", friction)):
            config = json.loads(json.dumps(base))
            for body in config["bodies"]:
                if body["name"].startswith("card_"):
                    body["friction"] = mu
            config["simulation"].update(save_bgeo=False, save_npy=True, save_every=5)
            path = root / f"{name}.json"
            path.write_text(json.dumps(config, indent=2))
            out = root / name
            out.mkdir()
            command = [str(fem / "build/release/cs_run"), str(path), "--frames", str(steps), "--output", str(out)]
            start = time.monotonic()
            try:
                result = subprocess.run(command, cwd=fem, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=480)
                code, log = result.returncode, result.stdout
            except subprocess.TimeoutExpired as exc:
                code = None
                log = (exc.stdout or b"").decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
                log += "\nTimed out after 480 seconds.\n"
            (out / "solver.log").write_text(log)
            (out / "run.json").write_text(json.dumps({"revision": REVISION, "build_patch": "GCC 12: add template disambiguator to two mesh-export casts", "friction": mu, "requested_steps": steps, "returncode": code, "wall_seconds": round(time.monotonic()-start, 2), "scope": "Prescribed hand motion; upstream physical-grip FEM config. A short prefix is not a completed shuffle."}, indent=2))
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
            for path in root.rglob("*"):
                if path.is_file():
                    z.write(path, path.relative_to(root))
        return archive.getvalue()


@app.local_entrypoint()
def main(friction: float = 0.04, steps: int = 20, out: str = "../string-card-runs/first"):
    import csv
    import io
    import json
    import zipfile

    destination = Path(out).resolve()
    if destination.exists():
        raise FileExistsError(f"Choose a new output directory: {destination}")
    if not 0 <= friction <= 2 or not 1 <= steps <= 3630:
        raise ValueError("friction must be 0..2 and steps must be 1..3630")
    data = run_comparison.remote(friction, steps)
    destination.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        archive.extractall(destination)
    print(f"Results: {destination}")
    complete = True
    for name in ("baseline", "modified"):
        receipt = json.loads((destination / name / "run.json").read_text())
        stats = destination / name / "stats.csv"
        with stats.open(newline="") if stats.exists() else io.StringIO("") as stream:
            rows = sum(1 for _ in csv.DictReader(stream))
        receipt["completed_steps"] = rows
        print(json.dumps(receipt, indent=2))
        complete &= receipt["returncode"] == 0 and rows == steps
    if not complete:
        raise RuntimeError("At least one run was incomplete; inspect its saved solver.log")
