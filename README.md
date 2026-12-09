<p align="center">
  <img src="assets/paralia-logo.svg" alt="Paralia" height="56">
</p>

<h1 align="center">parable</h1>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-BSD--2--Clause-183EFC.svg" alt="License: BSD-2-Clause (see LICENSE — generators/openlimbtt/data/ is CC BY-SA 4.0)"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-183EFC.svg" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/built%20on-OpenLimbTT-183EFC.svg" alt="Built on OpenLimbTT">
</p>

Synthetic limb scan generator and evaluation harness for paradigm, the Paralia scan-to-heatmap pipeline. Each case has known ground truth, so paradigm's output is scored against true values instead of unlabeled patient scans.

Shapes come from a port of the [OpenLimbTT](https://github.com/abel-research/OpenLimbTT) statistical shape model. Platform documentation: [paralia.io/docs](https://www.paralia.io/docs).

## Pipeline

| Step | Module | Output |
|---|---|---|
| Generate | `generators/openlimbtt/model.py` | Clean limb in mm, aligned to world Z; ground truth origin (0, 0, 0), axis (0, 0, 1), PCA coefficients |
| Perturb | `perturbations/` | Pose, decimation, holes, duplicate patches, noise, applied in that order in memory |
| Run | `runners/paradigm_adapter.py` | paradigm result through `paralia_sdk.ParadigmClient`, or a stub |
| Score | `evaluation/` | Origin and axis error, dR field comparison with a clean baseline, determinism check |
| Store | `pipeline.py` | Per-case JSON and STL files, `manifest.csv`, `aggregate.json` |
| Review | `viewer/` | Browser viewer: run overview, case grid, case detail, generation form |

## Install

```bash
pip install -e .              # installs paralia_sdk from GitHub
pip install -e ".[dev]"       # pytest, ruff
pip install -e ".[platform]"  # FastAPI server for the hosted deployment
```

## Usage

```bash
parable run --config examples/basic_run.yaml
parable sweep --config sweep.yaml
parable aggregate --run runs/dev_run --threshold dr_accuracy_pct=85
parable viewer --run runs/dev_run
```

`paradigm.mode: stub` (default) needs no paradigm service. `mode: api` calls the paradigm batch API at `PARADIGM_BATCH_API_URL` (default `http://localhost:8091`) with `API_INTERNAL_SECRET`. paradigm is a separate, private service.

A run writes:

```text
runs/<run_id>/
  run_meta.json
  manifest.csv              one row per case
  aggregate.json            severity curves (sweeps) and case list
  cases/<case_id>/
    case.json               seeds, ground truth, perturbation reports
    clean_mesh.stl
    perturbed_mesh.stl
    paradigm_result.json
    metrics.json
    dr_diff.npy             when a baseline comparison ran
    paradigm_intermediates/ heatmaps, in api mode with save_intermediates
```

A case that raises records `failure_stage: harness` and the run continues.

## Configuration

`config.py::RunConfig`; see `examples/basic_run.yaml`.

```yaml
run_id: dev_run
output_root: runs
num_cases: 10
base_seed: 12345
shape: {generator: openlimbtt, save_bone_mesh: false, save_perturbation_intermediates: false}
perturbations:
  translation:             {enabled: true,  min_abs_mm: 0.0,   max_abs_mm: 100.0}
  rotation:                {enabled: true,  min_degrees: 0.0,  max_degrees: 30.0}
  mesh_decimation:         {enabled: false, min_reduction: 0.1, max_reduction: 0.5}
  mesh_discontinuity:      {enabled: false, min_count: 0, max_count: 3, max_length_mm: 10.0}
  mesh_duplicate_boundary: {enabled: false, min_count: 0, max_count: 3, max_length_mm: 10.0}
  gaussian_surface_noise:  {enabled: false, min_sigma_mm: 0.0, max_sigma_mm: 2.0, clip_mm: 2.0}
paradigm: {mode: stub, save_intermediates: true, sdf_backend: pysdf}
evaluation: {dr_tolerance_mm: 1.0, determinism_check_every_n_cases: null}
```

Each perturbation draws its severity per case from `[min, max]`. Seeds for every stage derive from `base_seed`, so a run is reproducible.

Sweeps (`sweep_config.py::SweepConfig`) vary one perturbation at a time over listed `levels`, with `seeds_per_level` replicates. Replicates share seeds across levels and perturbations.

## Hosted deployment

`Dockerfile` and `railway.toml` deploy `parable.io.api` for the Paralia Website. Required variables: `API_INTERNAL_SECRET`, `ALLOWED_ORIGINS`, `PARADIGM_BATCH_API_URL`. Optional: `PARABLE_RUNS_DIR`. Runs are lost on restart and shared by all callers.

## License

BSD 2-Clause, except `parable/generators/openlimbtt/data/`, which is CC BY-SA 4.0. Meshes generated from the shape model may be adaptations of that data; read [`parable/generators/openlimbtt/NOTICE.md`](parable/generators/openlimbtt/NOTICE.md) before publishing generated data. See [`NOTICE`](NOTICE).

Contributing: [`CONTRIBUTING.md`](CONTRIBUTING.md).
