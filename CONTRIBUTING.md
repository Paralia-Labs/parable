# Contributing

## Setup

```bash
git clone https://github.com/Paralia-Labs/parable
cd parable
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
```

Stub mode (`paradigm.mode: stub`, the default) runs the full harness without paradigm access.

## Checks

```bash
ruff check . && ruff format --check .
parable run --config examples/basic_run.yaml
```

Before a pull request, also confirm:

1. Existing run directories still open in `parable viewer`. The viewer reads `metrics.json`, `case.json`, and `manifest.csv` from older runs.
2. If generation or seeding changed: two runs with the same `base_seed` produce identical files.

State in the pull request what was run.

Code, docstring, naming, and commit rules are in `CLAUDE.md`.

## Adding a perturbation

A perturbation is `apply_<name>_perturbation(mesh, ground_truth, rng, config) -> (mesh, ground_truth, report)`, in memory, with no file I/O.

1. `config.py`: add a config with `enabled`, `min_*`, `max_*`, and a validator enforcing `min <= max`. Add it to `PerturbationConfig`.
2. `perturbations/<name>.py`: implement it. Use only the given `rng`. Return `(mesh, ground_truth, {})` when disabled.
3. Ground truth: a rigid transform updates `origin_after`, `axis_after`, and `transform_matrix_4x4` (see `pose.py`). Any other change returns `ground_truth` unchanged.
4. `types.py`: add a seed field to `SyntheticCase` and an intermediate path to `CasePaths`.
5. `pipeline.py`: add the seed to `CaseSeeds` after the existing fields, call the perturbation, add its report to `defect_report`, and add manifest columns. Appending keeps existing seeds unchanged.
6. `viewer/static/index.html`: generation form, `normalizeRow`, grid filters, and the case detail defect report.

## Adding an algorithm runner

`runners/` has one adapter, for paradigm. `EvaluationResult` has paradigm-specific `dr_*` fields. To evaluate another algorithm, open an issue describing its output.

## The OpenLimbTT subpackage

`parable/generators/openlimbtt/data/` is CC BY-SA 4.0.

- Add no unrelated code to `parable/generators/openlimbtt/`.
- Import it only through `generators/openlimbtt_adapter.py`.

## Bug reports

Include the config, the parable and Python versions, and the paradigm mode. For a failed case, attach its `case.json` and `metrics.json`.
