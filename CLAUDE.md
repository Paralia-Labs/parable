# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
# paradigm has no workspace/path-dependency tooling set up (plain setuptools) —
# install it first, from its own directory, before installing parable.
pip install -e ../paradigm
pip install -e .

# Run a synthetic-data generation batch
parable run --config examples/basic_run.yaml
# or: python -m parable.cli run --config examples/basic_run.yaml

# Try the real paradigm call path (vs. the default config's mode: stub) —
# edit examples/basic_run.yaml's `paradigm.mode` to `api`, or copy it first.

# Review a completed run in the browser (Run overview -> Case grid -> Case detail)
parable viewer --run runs/dev_run
# or, from the same config used to generate it:
parable viewer --config examples/basic_run.yaml
```

There are no automated tests in this repo yet, and no linter/formatter configured.

## Architecture

Parable is a synthetic-test-data harness for the sibling `paradigm` project — it exists to generate cases with **known ground truth** (true origin, true axis, the exact PCA shape coefficients used) so paradigm's recovered values can be scored against something real, instead of eyeballing unlabeled patient scans. See the root `README.md` for the full data-flow diagram; the short version: generate a clean limb → perturb its pose → run paradigm → compare paradigm's recovered origin/axis against the perturbation's known ground truth → write everything to a per-case directory + a `manifest.csv` row.

**`runners/paradigm_adapter.py` is the only file that imports `paradigm.api`** — every other module in this codebase is paradigm-agnostic. If you need something from paradigm, it goes through this file, and only through `paradigm.api` (never `paradigm.core`/`paradigm.io` — those are paradigm's internals and may change shape). `mode="stub"` (the config default) is not legacy scaffolding — it's the only way to exercise the rest of the harness (generation, perturbation, ground truth, manifest writing) on a machine where paradigm's `pysdf` dependency can't build (e.g. Windows without Docker); `mode="api"` genuinely calls into paradigm and, on such a machine, every case just lands as `success=False, failure_stage="sdf"` in the manifest rather than crashing, since `paradigm.api` never raises.

**`generators/openlimbtt/` is a license-sandboxed subpackage** — it contains OpenLimbTT-derived code and vendored data (a mean-shape STL, a PCA component matrix, a linear regression model) under CC BY-SA 4.0, scoped by its own `LICENSE`/`NOTICE.md`. That license does **not** apply to the rest of this repository. `generators/openlimbtt_adapter.py` (outside the sandbox) is the only file elsewhere that imports into it — don't add other code inside `generators/openlimbtt/`, and don't import from it anywhere except that one adapter file. The reconstruction math there fixed two real bugs found in the original OpenLimbTT script during porting (see the module docstring in `generators/openlimbtt/model.py`) — if you ever re-port from upstream, re-check for both.

**Ground truth flows through, not around, the pipeline**: `types.py::GroundTruth` starts as the identity (`origin_before=(0,0,0)`, `axis_before=(0,0,1)` — true by construction, since `openlimbtt/model.py` aligns its output through paradigm's own `align_mesh_to_world_z` rather than asserting an axis convention) and gets updated by `perturbations/pose.py` with the *actual* applied rotation/translation (`origin_after`/`axis_after`/`transform_matrix_4x4`), plus the sampled `shape_pca_coefficients`. `evaluation/metrics.py` compares paradigm's recovered values against `origin_after`/`axis_after`, not the pre-perturbation identity — get this backwards and every metric is meaningless.

**Case identity vs. run identity**: each case gets an independent `shape_seed` and `pose_seed`, both derived from one `base_seed` via a single `np.random.default_rng` in `cli.py` — this is what makes a full run reproducible end to end. Don't introduce a second unseeded RNG anywhere in the generation/perturbation path.

The bigger future scope (defect-injection recipes beyond pose, per-pipeline-stage evaluation metrics) is documented in the root `README.md`'s "Where this is headed" section — none of it is built yet; don't assume `config.py`/`types.py` already support it beyond the fields that are actually there.

**Review viewer** (`viewer/`, served by `parable viewer`): a 3-level app (Run overview → Case grid → Case detail), pure client-side vanilla JS + Three.js against static artifacts — no live compute, unlike paradigm's viewer. `viewer/server.py` is a stdlib static server serving the app at `/` and the run directory under `/data/` (`.csv`/`.json`/`.stl` only — anything else 404s). Two additive fields exist purely to support it: `manifest.csv`'s `runtime_seconds` column, and a new `run_meta.json` sidecar (`paradigm_mode`, written once per run) — neither is read by anything in the generation/evaluation pipeline itself, only by the viewer. Status classification (pass/near-threshold/fail/stub, drives grid card color and which cases count toward overview stats) lives entirely in the viewer's JS, not in Python — `success`/`origin_error_mm`/`axis_error_degrees` plus `run_meta.paradigm_mode` are the only inputs it needs. Stub-mode runs and harness-level failures (`failure_stage == "harness"`, no case directory written at all) are excluded from overview statistics since they aren't real algorithm performance.
