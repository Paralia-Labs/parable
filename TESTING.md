# Testing gaps

CI (`.github/workflows/test.yml`) runs an end-to-end `mode="stub"` smoke test across Python
3.10/3.11/3.12 and checks that the built wheel ships its package data. That's the floor: it
catches "the harness doesn't run at all" and "the viewer's assets didn't get packaged," and
nothing finer.

There is still **no unit test suite**. This is a map of what's untested and why it matters,
for whenever there's time to close the gap — not a todo list to rush.

## Highest value first

- **`config.py`'s pydantic models** — the `enabled`/`min_*`/`max_*` + range-validator pattern every perturbation config follows (see `CLAUDE.md`'s "Adding a new perturbation type"). Cheap to test (no mesh generation needed) and catches a real class of bug: a validator that doesn't actually enforce `min <= max`, or a new perturbation config that doesn't follow the established shape.
- **One rigid-transform perturbation** (`perturbations/pose.py`) — its origin/axis math is exact and independently checkable (apply a known rotation/translation, assert the reported `origin_after`/`axis_after` match). The cleanest perturbation to start with because there's a hard-known-correct answer, not just "didn't crash."
- **One non-rigid perturbation** (e.g. `perturbations/mesh_decimation.py`) — the other reference shape (returns `ground_truth` unchanged, its own report dict). Confirms the "doesn't touch ground truth" contract, which every non-rigid perturbation depends on.
- **`evaluation/metrics.py::evaluate_pose_recovery`** — has a hard, known-correct answer whenever a known rigid transform is applied to a generated shape (see `CLAUDE.md`'s "Validation metrics" section for the reasoning behind this metric's shape).
- **A CLI smoke test** — `parable run --config <minimal config>` in `mode="stub"` end to end, asserting the run directory gets written with the expected files (`manifest.csv`, one `cases/*/` per case). Needs no external services (`mode="stub"` has zero paradigm dependency), so it's a good CI candidate once there's a CI workflow.

## Lower priority, but worth knowing about

- `runners/paradigm_adapter.py`'s `mode="api"` path — needs either a real reachable paradigm batch API or a mocked `paralia_sdk.ParadigmClient`, so it's a bigger lift than the stub-mode path above.
- The full validation-metrics layer (field self-consistency, determinism checks, severity sweeps, aggregation) — each has real, checkable behavior (see `CLAUDE.md`'s "Validation metrics" section for what's already been manually verified against real output), but wiring up realistic fixtures for these is a larger undertaking than the items above.
- `parable/viewer/static/index.html` — pure client-side vanilla JS, currently has zero test coverage of any kind (not even the Python-side pytest convention would apply here — this would need its own JS test setup).
