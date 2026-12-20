# STRING Agent

Use the same harness to investigate a failed grasp, run a humanoid action, or
write and evaluate a string solver. Start with the behavior you want to study.

| Goal | Open | Try first |
| --- | --- | --- |
| Watch a solver improve after failed trials | [Self-evolution](self_evolution/) | `evolve-solver "$SW_OUT/chains" --film` |
| Plan a G1 action or inspect a dribble | [Humanoid control](humanoid/) | `cases basketball` |
| Inspect a knot, a fold or a shirt sleeve | [Soft bodies](soft_body/) | `cases shoelace`, `cases cloth`, `cases dressing` |
| Start a reconstruction or robot experiment | [Shared harness](harness/) | `new "$SW_OUT/my-task" --object-id my_object` |

Run the examples from the repository root. Core commands use Python 3.10+
and NumPy. Set `H4D_PYTHON` to select your interpreter. Choose a fresh output
directory outside the checkout.

```sh
export SW_OUT="$HOME/string-runs"
bash String_Agent/harness.sh cases shoelace
bash String_Agent/harness.sh query lace_threading String_Agent/examples/lace_threading.json
bash String_Agent/harness.sh query lace_tail_lengths String_Agent/examples/lace_tail_lengths.json
bash String_Agent/harness.sh --help
```

Put `--out result.json` **before** a subcommand to save its JSON response.
The [examples](examples/) use small synthetic inputs. Each case describes its
assumptions, a check and a counterexample. The [tasks](../tasks/README.md)
own the actual scenes, controllers and recorded outcomes.

## Watch the solver change

```sh
bash String_Agent/harness.sh evolve-solver "$SW_OUT/chains" --film
bash String_Agent/harness.sh evolve-solver "$SW_OUT/chains" --verify
```

Open `$SW_OUT/chains/report.html`. Select a round to see the proposed code,
the change from the previous best, and measured motion for each chain.
The first two proposals fail different checks. A passing run writes an
importable `solver.py` and a short `response.wav`.

The built-in writer chooses from a finite set of methods using the measured
failures. For an external coding agent, use `--step` to get `NEXT.md` and
submit a candidate, or connect a trusted executable with `--writer`.
The [solver guide](docs/SOLVER_EVOLUTION.md) covers the A4 benchmark,
independent replay, scoring and recovery.

## Directory map

| Folder | Responsibility |
| --- | --- |
| [self_evolution](self_evolution/) | Solver proposals, trial execution, scoring, code diffs, plots and sound |
| [humanoid](humanoid/) | Joint targets, floating-base runs, support, contact timing and feedback |
| [soft_body](soft_body/) | Cloth, cords, materials, sections, loads, energy and response |
| [harness](harness/) | Command line, workspaces, experiment runner, checks, Events and Schemas |
| [solver_adapters](solver_adapters/) | MuJoCo observers, the offline contact adapter, build patches and source identities |
| [config](config/) | Camera and robot setups, capabilities and searchable cases |
| [examples](examples/) | Small requests and probes for the supported interfaces |
| [scripts](scripts/) | Launchers, native builds, optional reviews and validation |
| [docs](docs/) | Research stages, evidence requirements and interface guides |
| [tests](tests/) | Synthetic regression and integration tests |
| [claude](claude/README.md) | Claude Code workspace and launcher |
| [.agents/skills](.agents/skills/) | Reusable agent instructions discovered by the platform |
| [.codex/agents](.codex/agents/) | Read-only efficiency and physics reviewer definitions |

`harness.sh`, `python -m harness` and the existing `h4d` command share one
parser. Run the module from this directory or install the package.
[h4d.py](h4d.py) keeps earlier Python imports and `python -m h4d` available.

## Start a new study

```sh
bash String_Agent/harness.sh new "$SW_OUT/my-task" --object-id my_object
cd "$SW_OUT/my-task"
```

Open `TASK.md`, register observations in `inputs.json`, state the goal and
time window in `task.json` and record the environment in `runtime.json`.
The default profile uses two MANO hands for reconstruction and a YAM box
with two Sharpa hands for robot interaction. Select `--profile humanoid_short`
for a free-base humanoid draft. See the [pipeline](docs/PIPELINE.md),
[humanoid guide](docs/HUMANOID.md) and [Claude launcher](claude/README.md).

The [simulator guide](docs/SIMULATOR.md) covers supported measurements,
[offline contact](docs/OFFLINE_BACKEND.md) covers prescribed motion and
[Events and Schemas](docs/EVENTS.md) explains how to retain evidence.
An agent must check that a prior finding applies to the current experiment.

## Validate a checkout

Install the `validation` extras alongside the dependencies for your backend.
The native observer has been exercised on MuJoCo 3.3.7 and the humanoid
workflow on 3.7.0. Use separate environments for the two pinned extras.

```sh
python -B String_Agent/scripts/validate.py --out "$SW_OUT/agent-validation"
```

The validator requires a new directory. It records tests, source identities
and package checks. Synthetic tests cannot establish real-world task success.
