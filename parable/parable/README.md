# parable

Synthetic dataset generation and evaluation harness for the `paradigm` scan-processing algorithm.

Initial scaffold goals:

- Generate plausible synthetic limb cases through an OpenLimbTT adapter.
- Apply controlled pose perturbations: translation and rotation.
- Store ground truth for every case.
- Run the `paradigm` algorithm through a stable public API boundary.
- Compute origin and axis recovery metrics.
- Save run manifests, per-case metadata, and lightweight viewer-ready summaries.

This scaffold intentionally uses placeholder mesh generation. Replace `parable/generators/openlimbtt_adapter.py` with the OpenLimbTT integration when ready.

## Layout

```text
parable/
  pyproject.toml
  README.md
  parable/
    cli.py
    config.py
    types.py
    generators/
    perturbations/
    runners/
    evaluation/
    storage/
    viewer/
  examples/
    basic_run.yaml
```

## Quick start

```bash
cd parable
python -m venv .venv
source .venv/bin/activate
pip install -e .
parable run --config examples/basic_run.yaml
```

The default run writes to:

```text
runs/dev_run/
  manifest.csv
  cases/case_000001/
    case.json
    clean_mesh.obj
    perturbed_mesh.obj
    paradigm_result.json
    metrics.json
```

## Boundary with paradigm

`parable` should import only from a stable `paradigm.api` surface. Do not import individual internal algorithm steps directly from `paradigm.steps` or `paradigm.core`.

Expected future Paradigm API shape:

```python
from paradigm.api import ParadigmInput, run_scan_pipeline

result = run_scan_pipeline(ParadigmInput(mesh_path=case.paths.perturbed_mesh, case_id=case.case_id))
```

Until that API is ready, `parable.runners.paradigm_adapter` uses a fallback stub so the harness can run end-to-end.
