# Viewer

Browser app for reviewing and generating runs: run overview, case grid, case detail, and a generation form, with one tab per open run.

```bash
parable viewer                       # serve runs/
parable viewer --run runs/dev_run    # open a run first
```

`server.py` serves `static/` and the run API (see its module docstring). `static/index.html` is vanilla JavaScript and Three.js with no build step. `createBackendClient()` selects local URLs or the hosted `/api/parable/*` URLs when `window.__PARABLE_HOSTED__` is set.

Case status (pass, near threshold, fail, stub) is computed in the viewer from `success` and adjustable origin and axis error thresholds. Stub runs and harness failures are excluded from statistics.
