# Contributing to parable

Thanks for looking at this. `parable` generates synthetic limb-scan cases with known ground
truth and scores a scan-processing algorithm against them. It's developed as part of the
[Paralia](https://github.com/Paralia-Labs) platform and used there daily, and it's open
source because its shape-model generator builds on
[OpenLimbTT](https://github.com/abel-research/OpenLimbTT) — see
[Open source & licensing](README.md#open-source--licensing).

That dual life shapes what contributions fit. The generation and perturbation layers are
meant to be generally useful to anyone studying scan-processing robustness. The `paradigm`
runner and the hosted API are Paralia's own and will stay that way.

## Setup

```bash
git clone https://github.com/Paralia-Labs/parable
cd parable
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .
parable run --config examples/basic_run.yaml
parable viewer --run runs/dev_run
```

`mode: stub` is the default and needs no network and no `paradigm` access — it returns a
deliberately imperfect fake result so the rest of the harness (generation, perturbation,
ground truth, metrics, manifest writing) runs end to end. **You do not need access to
anything of Paralia's to develop against this repo.**

Two optional extras:

- `pip install -e ".[platform]"` — FastAPI/uvicorn, only for Paralia's hosted deployment.
- `pip install -e ".[openlimbtt-full]"` — OpenLimbTT's own toolkit (`ampscan`, which pulls
  VTK and PyQt5). Not needed by the generator; isolated because it doesn't install cleanly
  everywhere.

There is no linter or formatter configured. Match the surrounding style: type hints on
public functions, `snake_case`, units carried in identifiers (`origin_error_mm`,
`axis_error_degrees`), and private helpers prefixed with `_`.

## Where things live

`README.md`'s [Layout](README.md#layout) section is the map. The short version:

| | |
|---|---|
| `parable/generators/` | Makes a clean limb mesh from the OpenLimbTT shape model |
| `parable/perturbations/` | Applies controlled, cumulative defects to it |
| `parable/runners/` | Calls the algorithm under test |
| `parable/evaluation/` | Scores the result against ground truth |
| `parable/cli.py` | `run_config()` — the loop that ties those four together |
| `parable/viewer/` | The review UI, served by `parable viewer` |

## Adding a perturbation

This is the most common contribution and the pattern is settled. A perturbation is a pure
in-memory transform — `cli.py` owns all disk I/O:

```python
def apply_my_perturbation(mesh, ground_truth, rng, config):
    ...
    return mesh, ground_truth, report
```

1. **`config.py`** — add a pydantic config class following the `enabled` + `min_*` + `max_*`
   shape every other perturbation uses, with a `model_validator` enforcing `min <= max`.
   Severity is sampled per case from that range, never hardcoded.
2. **`perturbations/your_thing.py`** — implement the function above. Take all randomness from
   the `rng` you're handed; never create your own.
3. **Decide whether it moves ground truth.** This is the fork that matters:
   - *Rigid or affine* (like `pose.py`) — compose onto `transform_matrix_4x4` and update
     `origin_after`/`axis_after`.
   - *Anything else* (topology edits, per-vertex noise — like `mesh_decimation.py`,
     `mesh_discontinuity.py`, `gaussian_surface_noise.py`) — return `ground_truth`
     **unchanged** and describe what you did in your own `report` dict. Non-rigid defects
     have no meaningful effect on the true origin/axis, and pretending otherwise silently
     corrupts every metric.
4. **`cli.py::_run_one_case`** — draw a seed for your stage from `master_rng` **in a fixed
   position in the existing order**, and add your report under its own key in
   `defect_report`. Don't reorder existing draws: seeds are positional, and reordering
   changes every previously-generated run.
5. Update the README's Layout and Configuration sections.

`CLAUDE.md` has a longer walkthrough of the same path.

## Adding your own algorithm as a runner

**This is the known gap, and it's the contribution we'd most like help shaping.**

Right now `parable/runners/` contains one adapter, and `ParadigmConfig.mode` accepts only
`"stub"` or `"api"`. Plugging in a different scan-processing algorithm means returning a
`types.ParadigmResult` and living with an `EvaluationResult` carrying `dr_*` fields that are
specific to `paradigm`'s output. That's a real barrier and we know it.

The intended fix is additive: a `Runner` protocol with a neutral result type, a registry so
runners are selectable by name, and `paradigm`'s metrics moved into a runner-scoped block
rather than core fields. `paradigm` stays the default; nothing about it changes. If you want
to evaluate your own algorithm with `parable`, please open an issue describing its output
shape — that's the most useful input for getting the seam right the first time.

## Before you open a PR

There is no test suite yet — [`TESTING.md`](TESTING.md) explains what's untested, why it
matters, and where it would be most valuable to start. Contributions there are very welcome.

Until then, please check by hand:

1. `parable run --config examples/basic_run.yaml` completes and writes `manifest.csv` plus a
   `cases/case_*/` directory per case.
2. `parable viewer --run runs/dev_run` opens and the run renders — **including runs generated
   before your change.** The viewer reads `metrics.json` from existing run directories, so
   changing that shape breaks historical runs.
3. If you touched generation or seeding: two runs with the same `base_seed` produce identical
   output. Reproducibility is a headline property of this tool.
4. Say in the PR what you ran and what you didn't.

## The OpenLimbTT sandbox

`parable/generators/openlimbtt/data/` is CC BY-SA 4.0, not this repo's BSD-2-Clause. Two
rules:

- Don't add unrelated or proprietary code to `parable/generators/openlimbtt/`.
- Import into it only through `generators/openlimbtt_adapter.py`.

If you plan to **publish meshes** generated by this tool — as a dataset, as a paper's
supplementary data — read
[`parable/generators/openlimbtt/NOTICE.md`](parable/generators/openlimbtt/NOTICE.md) first.
Generated meshes are plausibly adapted material under ShareAlike. Using `parable` for your
own study carries no such obligation; redistributing its output may.

## Reporting bugs

Include the config you ran, the `parable` and Python versions, and whether you were in
`stub` or `api` mode. If a specific case failed, `case.json` and `metrics.json` from its
directory are the useful attachments.
