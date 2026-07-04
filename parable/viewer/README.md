# Viewer

A 3-level review app for a completed run: **Run overview → Case grid → Case detail**.
Serve it with:

```bash
parable viewer --run runs/dev_run
# or: parable viewer --config examples/basic_run.yaml
```

`server.py` is a stdlib-only static file server (mirroring `paradigm.io.devserver`'s
pattern) that serves the app itself (this directory's sibling `viewer/index.html`
and assets) at `/`, and the run directory's `manifest.csv`, `run_meta.json`, and
per-case `case.json`/`metrics.json`/`paradigm_result.json`/`*.stl` under `/data/`.
Everything else — CSV parsing, filtering, sorting, thumbnail rendering, the 3D
case view — is client-side vanilla JS + Three.js in `viewer/index.html`, no build
step.

- **Run overview**: total cases, pass rate, median/p95 origin & axis error,
  failure-stage histogram, worst cases.
- **Case grid**: `.cs-variant-card` thumbnails (lazily rendered from each case's
  `perturbed_mesh.stl`) color-coded pass/near-threshold/fail/stub, with
  first-class filters (status, threshold sliders, rotation/translation range,
  failure stage) and sorting, all in the left panel.
- **Case detail**: full interactive 3D mesh view with ground-truth (green) vs.
  recovered (orange) origin/axis overlaid, plus the full per-case JSON detail.

Status classification (drives grid color + overview stats) is documented in the
root `README.md`'s and `CLAUDE.md`'s viewer sections — gray for stub-mode runs
or harness-level failures (excluded from stats), red/yellow/green from
`success` plus adjustable origin/axis error threshold sliders.
