# Card shuffling: inputs, stages and outputs

The film is a rendered recording, not an interactive simulator. The
physical-grip example is an FEM simulation of 54 deformable cards and recorded
hand motion. Its CUDA solver requires Linux and an NVIDIA GPU; an Apple Silicon
Mac can render or inspect saved results but cannot run that solver directly.

## Assembly line

| Stage | Inputs | Outputs | Code or record |
| --- | --- | --- | --- |
| Prepare motion and geometry | Recorded hand trajectories, two hand meshes, card meshes, card material and contact settings. | Baked hand keyframes and a JSON scene with 54 cards, colliders and initial constraints. | `String_World/FEM/asset/hand_shuffle_phys/`, `String_World/FEM/app/config/hand_shuffle_phys.json` and `String_World/FEM/tool/gen_hand_shuffle.py`. |
| Advance dynamics | Scene, gravity and 2 ms step size, prescribed hand motion and physical parameters. Some card vertices are constrained during the initial grasp and released at steps 450 and 550. | New card positions and contact/solver measurements at each step. Hands follow prerecorded motion; this is not a new autonomous policy. | `String_World/FEM/app/cs_run/main.cpp`, `String_World/FEM/src/solver/` and `String_World/FEM/README.md`. |
| Record | Simulator states and numerical logs. | `stats.csv`, resolved config, optional position arrays, checkpoints and surfaces. | `String_World/FEM/src/solver/run.h` and `String_World/FEM/README.md`. |
| Analyze experience | Selected observations and physical quantities from specified runs. | Events and candidate schemas describing what was observed, its provenance and limitations. | `tasks/shuffle/experience/README.md` and `tasks/shuffle/experience/index.html`. These records cover multiple historical runs, not necessarily the film or a new run. |
| Render and explain | Saved states, camera, materials and lighting; the film additionally uses diagnostic channels and editorial overlays. | A video or image. The project card film colors contact force and plots minimum separation. | `Rendering/replay/README.md` and `Rendering/film/README.md`. Replay performs zero simulation steps. |

The 54 cards use `cloth_stvk` with density 800 kg/m³, material thickness
0.0003 m and bending stiffness 0.0018544 in the shipped configuration. Card
body friction is 0.02, thumb/card pair overrides are 0.7 and hand/card overrides
are 0.8. Pair friction normally uses the geometric mean of the two body values;
explicit pair overrides take precedence (`String_World/FEM/src/scene/scene.cpp`).
Changing the card friction also changes other non-overridden pair coefficients,
such as card–mat friction. It does not alter the explicit hand or thumb pairs.

## What is visually different?

Thin-shell cards can bend and interact, so a renderer can show per-card shape
and contact fields rather than only rigid blocks. In the film, the nodes are
colored by contact force on a 0.02–3 N logarithmic scale; the side view and plot
show separation. The look also depends on Blender/Cycles materials, lighting,
camera and compositing. A more realistic image is not validation of the physics.
Neither the film nor a short numerical run establishes that this solver is more
accurate than another simulator; that needs matched scenes, parameters, ground
truth and error measurements. The author's comparison concerns coverage of
materials and solver observables, not an independently reproduced benchmark here.

## Run a new input on Modal

Prerequisites: a working Modal CLI and a workspace allowed to run GPU jobs. This
uses a T4 and a bounded CPU build, both of which may incur charges. The image
build fetches the public upstream repository at the revision hard-coded in the
script, installs CUDA build dependencies and compiles the solver. The build
adds two C++ template disambiguators to the mesh exporter for GCC 12; it does
not change the physics. This compatibility patch is recorded in each receipt.

From the repository root, with `SW_OUT` set to an external directory:

```sh
modal run tasks/shuffle/modal_experiment.py --friction 0.04 --steps 20 --out "$SW_OUT/card-friction-004"
```

This runs two short independent prefixes: baseline card-body coefficient 0.02
and modified coefficient 0.04. The remaining inputs, including recorded hand
motion and explicit hand/card pair coefficients, are identical. It writes each
input JSON, solver log, run receipt, `stats.csv` and any saved position arrays
to a new output directory. It refuses to overwrite an existing output directory.
Inspect the return codes and the number of rows in `stats.csv` before treating a
run as completed. A 20-step run is 40 ms of simulation, before the initial
grasp constraints are released; it is a smoke test, not a full shuffle or proof
of performance. If the solver fails or times out, the output retains its log.

Create an interactive, local report from matched saved position arrays:

```sh
python -m pip install numpy
python tasks/shuffle/compare_runs.py "$SW_OUT/card-friction-004" --output "$SW_OUT/card-friction-004/report.html"
```

The plot compares the first 5,670 card vertices at matching steps; the saved
position arrays also contain the hand collider vertices. Differences between two
model runs are not errors against real-world measurements.

If Blender is installed, render a saved snapshot of the new simulation:

```sh
blender -b --factory-startup --python-exit-code 1 -P tasks/shuffle/render_positions.py -- \
  --run "$SW_OUT/card-friction-004/modified" --step 20 --output "$SW_OUT/card-friction-004/modified-20.png"
```

The renderer uses the actual saved positions and triangle connectivity, but
simple illustrative colors and lights; it shows the hand collision meshes, not
the higher-detail robot used in the film. Red and blue identify the two card
packets, not force. It takes no new physics steps.

The script is pinned to the upstream source revision; local changes to the
solver are not uploaded or used. It does not generate a film-style visualization
or run the language agent. Full-shuffle comparison, matching ground-truth data
and rendering the new trajectory are separate steps.
