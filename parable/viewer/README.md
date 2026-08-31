# Viewer

A 3-level review app — **Run overview → Case grid → Case detail** — with a tab
per open run and a "+ Generate a run" form, so you don't need an existing run
(or the CLI) to get started. Serve it with:

```bash
parable viewer                       # no runs yet — generate from the browser
parable viewer --run runs/dev_run    # opens that run as the first tab
parable viewer --config examples/basic_run.yaml
```

`server.py` is a stdlib-only server (mirroring `paradigm.io.devserver`'s pattern)
that serves the app itself at `/`, a run's data at `/data/<run_id>/<path>`
(`manifest.csv`, `run_meta.json`, per-case `case.json`/`metrics.json`/
`paradigm_result.json`/`*.stl`), and `/api/runs*` (list/create/status/cancel/
delete) wrapping a `parable.jobs.RunRegistry` — the same registry class backs
the hosted API (`parable/parable/io/api.py`), so generation behaves identically
whether you're running locally or through the hosted embed. Everything else —
CSV parsing, filtering, sorting, thumbnail rendering, the 3D case view, the tab
bar, the generate form — is client-side vanilla JS + Three.js in
`static/index.html` (beside this file), no build step. A `createBackendClient()` seam in it
is the only thing that differs between local and hosted mode (which URLs it
fetches); everything else is shared.

- **Run overview**: total cases, pass rate, median/p95 origin & axis error,
  failure-stage histogram, worst cases.
- **Case grid**: `.cs-variant-card` thumbnails (lazily rendered from each case's
  `perturbed_mesh.stl`) color-coded pass/near-threshold/fail/stub, with
  first-class filters (status, threshold sliders, rotation/translation range,
  failure stage) and sorting, all in the left panel.
- **Case detail**: full interactive 3D mesh view with ground-truth (green) vs.
  recovered (orange) origin/axis overlaid, plus the full per-case JSON detail.
- **Generate**: configure `num_cases`, `base_seed`, rotation/translation
  perturbation ranges, and `paradigm.mode` (stub/api), submit, and watch live
  progress (poll-based, cancelable) in a new tab — one generation runs at a
  time, additional requests queue.

Status classification (drives grid color + overview stats) is documented in the
root `README.md`'s and `CLAUDE.md`'s viewer sections — gray for stub-mode runs
or harness-level failures (excluded from stats), red/yellow/green from
`success` plus adjustable origin/axis error threshold sliders. Each open tab
keeps its own independent filter/sort/threshold state.
