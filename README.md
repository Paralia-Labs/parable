# parable

Synthetic dataset generation and evaluation harness for the `paradigm` scan-processing algorithm — a test bench for debugging and improving paradigm's scan-to-heatmap pipeline against known-ground-truth synthetic data instead of real (unlabeled) patient scans.

Current scope:

- Generate anatomically plausible synthetic limb cases via a real port of [OpenLimbTT](https://github.com/abel-research/OpenLimbTT)'s PCA statistical shape model.
- Apply controlled, cumulative perturbations — pose (random rotation + translation), isotropic scale, mesh decimation, mesh holes (topology defects), and gaussian surface noise — each independently enabled and each sampling its own severity per case from a `min`/`max` range.
- Store ground truth for every case (true origin/axis, the transform applied, the PCA coefficients used to generate the shape).
- Run `paradigm` through its stable in-process API boundary (`paradigm.api`).
- Compute origin/axis recovery metrics.
- Save run manifests, per-case metadata, and artifacts.

## How this fits together

```mermaid
flowchart TD
    subgraph Generation["1 . Generate clean case"]
        A[seed] --> B["generators/openlimbtt/model.py:\nsample 32 calibrated PCA coeffs\n-> LR.pkl -> reconstruct\n(against paradigm-aligned mean)"]
        B --> C["clean_mesh.stl (+ bone_mesh.stl if save_bone_mesh)\nground truth: origin=(0,0,0), axis=(0,0,1),\nPCA coefficients"]
    end

    subgraph Perturb["2 . Perturb (cumulative, in-memory: pose -> scale -> decimation -> hole -> noise)"]
        C --> D1["apply_pose_perturbation:\nrandom rotation + translation\n(rigid transform)"]
        D1 --> D2["apply_isotropic_scale_perturbation:\nrandom uniform scale\n(rigid transform, composes onto\nprevious transform_matrix_4x4)"]
        D2 --> D3["apply_mesh_decimation_perturbation:\nrandom face-count reduction\n(fast_simplification; non-rigid)"]
        D3 --> D4["apply_mesh_hole_perturbation:\nrandomized flood-fill hole growth\n(non-rigid; boundary_edges reported\nfor 3D-viewer highlighting)"]
        D4 --> D5["apply_gaussian_surface_noise_perturbation:\nrandom per-vertex noise\n(non-rigid — ground truth unchanged)"]
        D5 --> E["perturbed_mesh.stl (only mesh written\nby default — see Performance below)\nupdated ground truth: origin_after, axis_after\ndefect_report: {pose, isotropic_scale,\nmesh_decimation, mesh_hole, gaussian_surface_noise}"]
        Fx["future: topology defects beyond holes\n(self-intersections, orphan fragments,\nboundary rim tilt, ...)\n— not implemented yet"] -.-> D4
    end

    subgraph Run["3 . Run paradigm"]
        E --> G["paradigm.api.run_scan_pipeline\n(ParadigmInput: mesh, params)"]
        G --> H{"pysdf available?"}
        H -->|"yes (Docker/CI)"| I["ParadigmOutput:\norigin, primary_axis, cap info,\ndr_min/max, debug"]
        H -->|"no (e.g. this machine)"| J["ParadigmOutput:\nsuccess=False\nfailure_stage='sdf'\n(clean failure, not a crash)"]
    end

    subgraph Score["4 . Evaluate"]
        I --> K["evaluate_case:\norigin_error_mm, axis_error_degrees, cap_detected,\ndr_accuracy_pct field self-consistency (mode=api),\nsampled determinism check -> EvaluationResult"]
        J --> K
    end

    subgraph Store["5 . Persist"]
        K --> L["case.json, metrics.json,\nparadigm_result.json,\nmanifest.csv row"]
    end

    subgraph Review["6 . Review & generate"]
        L --> M["parable viewer:\nRun overview -> Case grid -> Case detail,\nvariant-card gallery, filter/sort,\ntabs per open run"]
        M --> N["spot failure clusters —\ntoday's five perturbation stages (pose,\nscale, decimation, holes, noise)\nplus a magenta boundary-edge highlight\nfor mesh_hole cases in the 3D viewer"]
        O["+ Generate a run\n(configure num_cases/seed/perturbations\nin the browser, jobs.py::RunRegistry\nruns it, one at a time)"] -.-> A
    end
```

Boxes 1–6 are implemented and working today (shape generation, all five perturbation stages — pose, isotropic scale, mesh decimation, mesh holes, gaussian surface noise — the full validation metrics layer, severity sweeps + aggregation, and the review viewer including the severity-curve/defect-similarity/field-comparison additions). Box `Fx` (topology defects beyond holes — self-intersections, orphan fragments, boundary rim tilt) is the remaining future work — see "Where this is headed" below.

## Layout

```text
parable/
  pyproject.toml
  requirements.txt           # pip deps for the hosted API's Docker image (mirrors paradigm's own)
  Dockerfile                 # hosted API, deployed as its own Railway service (see io/api.py's docstring)
                              #   NOTE: railway.toml for this service lives one level up, at
                              #   06_Code/paralia/railway.toml, not here — see that file's own comment
  README.md
  examples/
    basic_run.yaml
  viewer/                    # the review viewer app (served by `parable viewer`)
    index.html               #   3-level UI + tabs per open run + a generate form
  parable/                   # the importable package
    cli.py                   # run_config(): the core generate->perturb->paradigm->evaluate->manifest loop;
                              #   run() (the CLI entrypoint) is a thin wrapper loading a YAML config
    config.py                # pydantic RunConfig — see "Configuration" below
    types.py                 # GroundTruth, CasePaths, SyntheticCase, ParadigmResult dataclasses
    math_utils.py            # normalize, random_unit_vector, rotation_matrix, axis_angle_error_degrees
    jobs.py                  # RunRegistry: the one shared job queue/progress/cancel implementation,
                              #   used by both viewer/server.py (local) and io/api.py (hosted)
    generators/
      openlimbtt_adapter.py  # thin call-through — the ONLY file outside the sandbox that touches it
      openlimbtt/            # SANDBOXED — see its own NOTICE.md/LICENSE (CC BY-SA 4.0 data)
        model.py             #   ported reconstruction logic; scales output to mm at the source
                              #   (see "OpenLimbTT integration" below)
        data/                #   vendored Mean-Limb.stl, Components16.npy, LR.pkl
    perturbations/           # every apply_x_perturbation(mesh, ground_truth, rng, config) is a pure
                              #   in-memory Mesh -> Mesh transform — cli.py owns all disk I/O (see Performance)
      pose.py                # apply_pose_perturbation: random rotation + translation (rigid transform)
      isotropic_scale.py     # apply_isotropic_scale_perturbation: random uniform scale (rigid transform,
                              #   composes onto the previous transform_matrix_4x4)
      mesh_decimation.py     # apply_mesh_decimation_perturbation: random face-count reduction via the
                              #   fast_simplification library (non-rigid — ground truth left unchanged)
      mesh_hole.py            # apply_mesh_hole_perturbation: randomized flood-fill hole growth, boundary
                              #   edges reported for 3D-viewer highlighting (non-rigid)
      gaussian_surface_noise.py # apply_gaussian_surface_noise_perturbation: random per-vertex noise
                              #   (non-rigid — ground truth left unchanged)
    runners/
      paradigm_adapter.py    # the ONLY file that calls into paradigm.api
    evaluation/
      metrics.py             # evaluate_pose_recovery: origin_error_mm, axis_error_degrees
    storage/
      io.py                  # write_json, append_manifest_row
    viewer/
      README.md              # viewer usage + architecture notes
      server.py              # stdlib server backing `parable viewer` — static files + /api/runs* (local)
    io/
      api.py                 # FastAPI transport backing the hosted embed — same RunRegistry, gated by a
                              #   shared secret, reached only through the Website's proxy routes
```

## Configuration (`config.py::RunConfig`)

```yaml
run_id: dev_run
output_root: runs
num_cases: 10
base_seed: 12345

shape:
  generator: openlimbtt      # only "openlimbtt" is real; the name is kept for future generators
  save_bone_mesh: false       # write bone_mesh.stl alongside clean_mesh.stl (OpenLimbTT's reconstruction
                              #  splits cleanly into skin + bone; paradigm only consumes skin — bone is
                              #  saved as a forward-looking artifact, not used by anything yet)
  save_perturbation_intermediates: false  # the perturbation chain runs entirely in memory by default
                              #  (see Performance below) — set true to also write each stage's own mesh
                              #  (perturbed_pose.stl, perturbed_scale.stl, ...) for debugging one stage

perturbations:
  # Every perturbation follows enabled + min_* + max_* — magnitude is sampled
  # once per case from [min, max], not read as a fixed constant, so a single
  # run spans a real severity spectrum with a configurable floor.
  translation:            { enabled: true,  min_abs_mm: 0.0,   max_abs_mm: 100.0 }
  rotation:               { enabled: true,  min_degrees: 0.0,  max_degrees: 30.0 }
  isotropic_scale:        { enabled: false, min_factor: 0.95,  max_factor: 1.05 }
  mesh_decimation:        { enabled: false, min_reduction: 0.1, max_reduction: 0.5 }
  mesh_hole:              { enabled: false, min_count: 0, max_count: 3, max_length_mm: 10.0 }
  gaussian_surface_noise: { enabled: false, min_sigma_mm: 0.0, max_sigma_mm: 2.0, clip_mm: 2.0 }

paradigm:
  mode: stub                 # "stub" (fake result, no paradigm dependency) or "api" (the real thing)
  save_intermediates: true   # ask paradigm.api to write per-case intermediate artifacts (heatmap.json etc.)
```

`isotropic_scale` defaults to `enabled: false` for a reason beyond convenience: even when enabled,
its results aren't scored by any metric today, and won't be without first revisiting the design
decision in `CLAUDE.md`'s "Validation metrics — implemented" section — `paradigm` has no scale-recovery
mechanism to validate against.

Each case gets its own `shape_seed`/`pose_seed`/`scale_seed`/`decimation_seed`/`mesh_hole_seed`/`noise_seed` — one per generation/perturbation stage — all derived from `base_seed` via one `master_rng` in `cli.py::run_config`, drawn in the same fixed order every case, so a full run is reproducible end to end.

## OpenLimbTT integration

Clean limb generation is a real port of OpenLimbTT's PCA statistical shape model, not a placeholder. The original script (`Generate Random Synthetic Model.py`) samples 32 calibrated PCA coefficients, runs them through a bundled linear regression model (`LR.pkl`) to predict anatomically-consistent full-model (skin+bone) coefficients, and reconstructs `mean_vertices + Σ(mode_i · coefficient_i)`.

Two real bugs in the original were fixed during porting: an unparenthesized vertex-sum statement silently dropped modes 3–32 of 32 from the reconstruction (this port sums across all 32), and sampling was unseeded (this port takes an explicit seed, since the seed is itself a ground-truth field).

`Mean-Limb.stl`'s raw (unwelded) vertex order is a straight concatenation of the skin surface's triangles followed by the bone surface's — confirmed empirically by comparing vertex counts against the standalone `Mean-Skin.stl`/`Mean-Bones-Full-Size.stl` files. `model.py::reconstruct()` uses this to split one reconstruction pass into both a skin mesh (what parable actually generates cases from — paradigm only ever sees a scan surface, never bone) and a bone mesh (saved as an optional artifact via `save_bone_mesh`, not consumed by anything yet — cheap scaffolding for if/when bone data becomes useful).

OpenLimbTT's vendored data (`Mean-Limb.stl`, `Components16.npy`) is meter-scale, but every mm-labeled perturbation magnitude elsewhere in this repo (`translation.max_abs_mm`, `gaussian_surface_noise.sigma_mm`/`clip_mm`) and evaluation metric (`origin_error_mm`) assumes millimeters — and so does `paradigm`'s own real (non-stub) SDF engine (`paradigm/core/sdf.py`'s `voxel_size`/`pad`/convergence constants are hardcoded mm values). `model.py::reconstruct()` converts once, at the source (`recon = recon * 1000.0`, immediately after the PCA reconstruction, before the skin/bone split), so every downstream consumer inherits correct millimeter-scale coordinates without needing its own conversion.

All OpenLimbTT-derived code and vendored data (the STL mean shape, the PCA component matrix, the regression model) live in `generators/openlimbtt/`, sandboxed behind their own `LICENSE` (CC BY-SA 4.0) and `NOTICE.md` — that license applies **only** to that directory, not the rest of this repository. See `generators/openlimbtt/NOTICE.md` for the full attribution and citation.

## Boundary with paradigm

`parable` imports only from `paradigm.api` — a stable, in-process function-call surface. Never import individual internal algorithm steps directly from `paradigm.core` or `paradigm.io`. (paradigm has a *second* API, `paradigm.io.api` — the FastAPI HTTP transport used by the deployed web viewer; that one is not for parable, and parable never touches it.) `parable/runners/paradigm_adapter.py` is the only file in this codebase that imports `paradigm.api` — every other module goes through it.

```python
from paradigm.api import ParadigmInput, run_scan_pipeline

result = run_scan_pipeline(ParadigmInput(mesh_path=case.paths.perturbed_mesh, case_id=case.case_id))
```

`parable.runners.paradigm_adapter` also supports `mode="stub"` (the config default), a fixed fake result used to exercise the rest of the harness (generation, perturbation, ground truth, manifest writing) independent of paradigm — not legacy scaffolding, but a deliberate option for environments where paradigm's `pysdf` dependency isn't available (confirmed broken on Windows without Docker; `mode="api"` still runs safely there, since `paradigm.api` never raises — every case just lands as `success=False, failure_stage="sdf"` in the manifest instead of crashing the run).

## Quick start

```bash
cd parable
python -m venv .venv
source .venv/bin/activate
pip install -e ../paradigm   # paradigm has no workspace/path-dependency tooling set up; install it first
pip install -e .
parable run --config examples/basic_run.yaml
parable viewer --run runs/dev_run   # or just `parable viewer` — generate directly from the browser
```

The default run writes to:

```text
runs/dev_run/
  manifest.csv
  cases/case_000001/
    case.json
    clean_mesh.stl
    perturbed_mesh.stl   (the only mesh written by default — see Performance below)
    perturbed_pose.stl, perturbed_scale.stl, perturbed_decimation.stl, perturbed_mesh_hole.stl
                         (if shape.save_perturbation_intermediates is enabled)
    bone_mesh.stl        (if save_bone_mesh is enabled)
    paradigm_result.json
    metrics.json
    paradigm_intermediates/   (if paradigm.save_intermediates and mode=api)
```

If a single case raises unexpectedly, `cli.py` catches it and records a `failure_stage="harness"` manifest row rather than aborting the rest of the run — useful right now since `mode="api"` fails every case at the sdf stage on machines without `pysdf`.

## Performance

The five-stage perturbation chain runs entirely in memory — each `apply_x_perturbation` is a pure `Mesh -> Mesh` transform with no disk I/O of its own; `cli.py::_run_one_case` reads the clean mesh once and writes the final perturbed mesh once, instead of every stage round-tripping through its own STL file. Set `shape.save_perturbation_intermediates: true` to restore a per-stage STL file for debugging one perturbation in isolation (default `false`, the fast path).

This, plus a matching fix to `paradigm`'s binary STL reader/writer (vectorized numpy I/O instead of a per-triangle Python loop — see `paradigm/CLAUDE.md`), took a 10-case `mode="stub"` run from ~17.5s to ~2.2s measured locally (~8x), with confirmed linear scaling to 50 cases. Full profiling data, the options considered, and why each was (or wasn't) worth doing live in `01_Docs/Design_Rationale/070526_Parable_Performance_Trade_Study_0.0.md` at the `PAR-2026_PARALIA` project root (three levels up from this file, not inside `parable/` or `06_Code/`) — read that before changing perturbation I/O patterns or `mesh_io.py` again.

## Severity sweeps — dose-response curves against a pass/fail threshold

A plain run (above) draws each case's perturbation severities independently at random — good for
exploratory/stress testing, but it doesn't answer "at what severity does `paradigm` start to fail?" A
**severity sweep** answers that directly: it tests one perturbation at a time across a range you set,
with every other perturbation switched off, so any accuracy drop is attributable to that one alone.

**From the browser**: open the Generate form and set **Run type** to "Severity sweep." Two settings
apply to every perturbation you enable, not per perturbation — **Resolution** (how many severities to
test, evenly spaced across each enabled perturbation's range) and **Replicates** (how many
independently-generated specimens to test at each severity, so the reported result is an average rather
than one lucky or unlucky sample) — plus a **Pass threshold** (%, default 90): the minimum fraction of
the output grid that must be within tolerance of ground truth for a case to count as a pass, which
drives the severity curves' dashed acceptance line and where they mark the algorithm as having crossed
it. Below that, each of the 8 sweepable perturbations gets one row: toggle it on, set **Min** and
**Max** for its range — that's the whole surface per perturbation, no per-perturbation replicate count,
no discrete list of values to type, no fixed-companion fields (the mesh-hole/mesh-duplicate-faces
perturbations each have two sweepable axes — count and length — sharing one perturbation; whichever one
you're not sweeping is held at a sane built-in constant automatically). A live estimate under the rows
shows roughly how many cases your current settings will run, so a too-wide range or too-high
Resolution/Replicates is visible before you submit, not discovered by waiting. `isotropic_scale` isn't
sweepable — `paradigm` has no scale-recovery mechanism, so there's no ground truth to score it against.

**From the CLI**: `parable sweep --config <path/to/sweep.yaml>`, reading a `SweepConfig` YAML file
directly (see `sweep_config.py` for the full schema — its own field is named `perturbations`, matching
the code's internal `PERTURBATION_FIELD_MAP` — including explicit per-level `levels` lists and
per-perturbation `fixed_params`: the full generality the browser form deliberately doesn't expose).
This is the only way to hand-author and version-control a specific sweep definition, since the browser
form doesn't save/load its own state as a file.

**What appears once a sweep finishes**: open it in the viewer like any other run. A **severity-curve
panel** appears on the Run Overview for every swept perturbation — mean ± SE of that perturbation's
metric (`axis_error_degrees`/`origin_error_mm` for rotation/translation, `dr_accuracy_pct` — scored
against your submitted Pass threshold — for every other perturbation) against severity, with a dashed
acceptance line and a marked crossing point: the answer to "at what severity does this start to fail."
This panel is sweep-only — a plain run has no dose-response curve to show, since only one severity was
drawn per perturbation rather than a swept range.

## Defect similarity — the birds-eye view, for any run

Every case — plain run or sweep — already records its own severity per perturbation and, whenever
`mode="api"` scored it, a `dr_accuracy_pct`. `write_aggregate` now runs after *every* generation, not
just sweeps, so `aggregate.json`'s `cases` list (and the UMAP chart it feeds) shows up for a plain run
too, not only a sweep. This is the tool's primary intended use for finding out where `paradigm` breaks:
**run a plain, `mode="api"` batch with several perturbations enabled** — each case independently draws
its own random severity for every enabled perturbation at once, a fully-combined, realistic-damage
specimen — and open the run's Defect Similarity panel.

The panel is two views, read top to bottom. **Impact on accuracy** ranks each varying perturbation by
how strongly it correlates with case outcome — the direct answer to *which* perturbation or value is
causing the most error and which are safest, for any run type, not just sweeps. This closes a real gap:
the severity-curve panel (dose-response curves) only renders for sweep runs, so a combined/plain run —
arguably the more realistic case — previously had no chart-level answer to "which perturbation matters
most" at all, only an indirect inference from the UMAP scatter below. **Defect similarity (UMAP)**
answers a different question. Each case is one point, positioned by UMAP dimensionality reduction over
its own defect severities (rotation, translation, scale, decimation, holes, duplicates, noise) so
similar-defect cases sit near each other, colored on a continuous gradient centered on the accuracy
threshold (red = well below it, yellow = right at it, green = comfortably above) — do certain
*combinations* of defects tend to co-occur and cluster into recognizable failure modes, structure a
per-perturbation ranking can't show. Thin arrows on the chart show which direction each defect trends
toward within the embedding's own geometry (structural, not itself an accuracy measure — that's the
ranking above), and clusters carry a short label (e.g. "high rotation, low noise") describing what
distinguishes them, with duplicate-text labels from separate clusters merged and every label routed
around collisions with the others rather than stacking illegibly — hover any point for its exact values.
Drag the threshold slider to see the acceptance boundary move live. Download either chart as SVG or PNG
and its title, legend, and labels all travel with it — it's not just a picture of dots. For a
perturbation's full dose-response curve rather than a single run's correlation, or to drill into one
specific failing case, use the severity-curve panel (sweep runs) or a case's own detail view.

Note: each case's underlying synthetic-limb anatomy (`shape_pca_coefficients`) is recorded too, but is
*not* part of this chart's position — mixed in, it swamped the actual defect signal (anatomy alone
carried far more of the distance metric than every defect combined), so position reflects defects only.

An earlier version of this tool called a hand-curated combined-defect case a "profile," requiring a
separately hand-written `SweepConfig` YAML list to populate this chart at all. That concept is gone —
every case is just a case, and the chart reads directly from each one's own recorded severities.

**Cost**: a sweep always uses `paradigm`'s deterministic `"handrolled"` SDF backend (the UI sets this
automatically when you switch to sweep mode; the CLI's `SweepConfig.paradigm` defaults to it too) —
trustworthy per-severity numbers matter more here than raw speed, unlike a plain run's fast `"pysdf"`
default, so a sweep isn't directly time-comparable case-for-case with a same-sized plain run. Total case
count for a sweep is `(enabled perturbations) × Resolution × Replicates` — the Generate form's live
estimate computes this for you. Every non-invertible perturbation's case also costs a second "baseline"
invocation for the field-consistency check — except sibling cases sharing the same replicate slot
(`cli.py::run_sweep`'s `baseline_cache`) reuse an already-computed baseline instead of recomputing it,
so this roughly washes out rather than doubling cost. With the grid-free `"handrolled"` backend (see
`paradigm/CLAUDE.md`'s "Architecture: grid-free evaluation", ~6.3-7.6s/invocation), the default 5×3
settings across all 8 perturbations is 120 cases, roughly **~14 minutes** in `mode="api"` — smaller
sweeps (fewer perturbations enabled, or a lower Resolution/Replicates) scale down proportionally. Both
the local devserver and the hosted
service run every generation (plain or sweep) through one shared, single-worker queue, so a sweep
occupies that worker for its full duration — a queued sweep will hold up anyone else's plain run behind
it until it finishes.

## Hosted deployment (generate/review from `paralia.io/apps/parable`)

The Website's `/apps/parable` embed talks to a parable Railway service exactly the way it already talks to paradigm's — see `parable/parable/io/api.py`'s module docstring for the full reasoning (a separate service, not merged into paradigm's, so a long generation never blocks paradigm's live viewer). All the code for this is in place; standing it up needs a few account-level steps only you can do:

1. **Add a new Railway service** in the same Railway project paradigm's service already lives in, pointed at this repo, Dockerfile builder. **Root Directory: `06_Code/paralia`** (the parent of both `parable/` and `paradigm/` — not `06_Code/paralia/parable`), **Dockerfile Path: `parable/Dockerfile`**. The wider root directory is required: `parable/Dockerfile` installs `paradigm` by `COPY`ing its source from the build context (see the Dockerfile's own comment) rather than a second `pip install git+https://...` clone of this repo, which fails — `kotegc/Paralia` is private, and that second clone has no credentials of its own inside the build (Railway's own GitHub integration already checked the repo out once, with proper auth; reuse that instead of re-fetching). **Railway auto-discovers `06_Code/paralia/railway.toml`** (note: *not* inside `parable/` — it has to sit at whatever Root Directory is set to) for the Dockerfile-builder/healthcheck settings; if Root Directory is ever changed again, that file needs to move with it, or Railway silently falls back to its own auto-detect builder ("railpack") and fails on a directory holding several unrelated projects.
2. **Set its environment variables** — reuse the project's existing shared `API_INTERNAL_SECRET` variable (Railway lets you share one variable across multiple services in a project, rather than retyping it) and `ALLOWED_ORIGINS` (same value as paradigm's service, e.g. `https://www.paralia.io`). Optionally set `PARABLE_RUNS_DIR` if the container's default temp directory isn't suitable.
3. **Deploy it**, then copy its public URL (e.g. `https://parable-api-production.up.railway.app`).
4. **On the Website (Vercel) side**, add one new environment variable: `PARABLE_API_URL` set to that URL — see `Website/.env.example` for the exact name and a one-line description of each var it depends on.
5. **Redeploy the Website.** `/apps/parable` should then show the same generate/multi-tab experience as the local devserver, backed by the new service instead of your own machine.

Runs on the hosted service are ephemeral (lost on restart/redeploy, same as paradigm's own uploaded meshes) and shared across every authenticated user — there's no per-user isolation, matching how paradigm's hosted compute already works today. Neither of those is a code limitation to fix later without a product decision first (persistent storage, per-user run scoping) — they were confirmed as the intended v1 behavior when this was designed.

## Where this is headed (confirmed next direction)

Generation (both local and hosted), five perturbation stages (pose, isotropic scale, mesh decimation, mesh holes, gaussian surface noise), the full validation metrics layer, severity sweeps, aggregation, and the multi-tab review viewer (including the severity-curve, defect-similarity, and field-comparison additions) are all built. What was designed and is now implemented, derived from first principles about what `paradigm` can actually be validated against rather than "more metrics of the same shape":

- **Field self-consistency scoring**: `paradigm`'s deviation field (`dR`) has no independently-known correct value for any specimen, real or synthetic — the only ground truth available is comparing the field recovered from a *damaged* scan against the field recovered from the same specimen's own baseline. `cli.py::_run_one_case` does a dual invocation (perturbed mesh, then the post-pose-scale `scaled` mesh in-memory) whenever `mode="api"`, and `evaluation/field_metrics.py` computes `dr_accuracy_pct` (percentage of the output grid within tolerance), RMS/max/p95 magnitude, and a spatial breakdown by anatomical position (distal/shaft/proximal).
- **Three-tier structural outcome, not two**: crash (`success=False`), degraded fallback (`cap_detected=False`, now read from `paradigm.api`'s `ParadigmOutput.metrics` by `runners/paradigm_adapter.py`), and accuracy-scored success. In a well-designed algorithm crashes should be rare; the interesting signal is the accuracy distribution among the cases that *do* return a result, which is what `dr_accuracy_pct` is for.
- **`isotropic_scale` is implemented but deliberately unscored** (and defaults `enabled: false` above for exactly this reason) — `paradigm` has no scale-recovery mechanism, and there's no real-world scenario where a realistically leg-sized scan's absolute scale is even knowable to be "wrong." The perturbation stays as a real capability — it just doesn't feed any metric, and `sweep_config.py::PERTURBATION_FIELD_MAP` has no entry for it either.
- **Determinism & backend comparison as a reusable capability**: `sdf_backend` (`config.py::ParadigmConfig.sdf_backend`) is a first-class config field threaded through `run_paradigm`, given the confirmed `pysdf` non-determinism finding. It defaults to `"pysdf"` for a plain `RunConfig` run (matching `paradigm`'s own default and keeping ordinary runs fast — the pure-numpy `handrolled` path is ~8 min/invocation without the `numba` extra, a real perf regression when this was briefly the global default); `sweep_config.py::SweepConfig.paradigm` defaults to `"handrolled"` instead, since sweeps are where trustworthy per-severity numbers matter most and the extra cost is worth it there specifically. `evaluation/determinism.py::check_repeat_determinism` runs a sampled repeat invocation (`EvaluationConfig.determinism_check_every_n_cases`) and diffs `dr` grids — confirmed empirically that two `handrolled` runs on identical input are bit-identical. The full `pysdf`-vs-`handrolled` trade study itself is a separate future write-up, not built here.
- **Defect similarity**: the viewer's headline addition — a UMAP scatter of every case in a run (plain or sweep), positioned by defect-severity similarity, colored on a continuous gradient centered on the accuracy threshold, with a live threshold slider, loading-vector arrows, and descriptive cluster labels. Populated from any run's own recorded cases, not a separately-curated list — see "Defect similarity — the birds-eye view, for any run" above. Shows *where* the algorithm stays valid, not just a mean-error-vs-severity number.
- **A structured severity-sweep mode and aggregation layer**: `sweep_config.py::SweepConfig`/`expand_sweep` produce a severity-level × seed-count case grid with blocked/paired seeding (same synthetic specimen and perturbation-direction draw reused across severity levels, sharpening the dose-response curve); `evaluation/aggregate.py::write_aggregate` computes per-perturbation mean/SE/pass-rate/threshold-crossing into `runs/<run_id>/aggregate.json`. `RunConfig`'s original random-in-range mode is untouched, still the right tool for exploratory/stress-test runs.
- **Topology defects beyond holes**: named, parameterized perturbations beyond today's geometric ones — `mesh_hole.py` already covers open-boundary holes; still missing are self-intersections, orphan fragments, and scan-boundary defects (jagged/tilted proximal rim, missing bands). These don't compose into `GroundTruth`'s rigid-transform shape — `gaussian_surface_noise.py`/`mesh_decimation.py`/`mesh_hole.py` are the existing precedents for a perturbation with its own non-rigid report shape. Each case would carry an explicit recipe (e.g. "clean_model_041 + 17° rotation + 8° rim tilt + 3 orphan artifacts") so failure conditions become describable, not just observable. **This is the one remaining item not yet built.**
- **Review UI**: the severity-curve panel, UMAP defect-similarity chart, field-comparison heatmap card, determinism card, and cap-detection indicator all slotted into the existing card/filter/sort machinery without a rework, as anticipated.

See `CLAUDE.md`'s **"Validation metrics — implemented"** section for the concrete schema (`EvaluationResult`), the dual-invocation architecture (including a baseline-mesh correction made during implementation — the comparison baseline is the post-pose-scale mesh, not the original pre-perturbation one), and the full rationale behind each item above, and its **"Adding a new perturbation type"** section for the concrete checklist (which files a new perturbation touches, the established `enabled`/`min_*`/`max_*` config convention, and — importantly — the fork between perturbations that compose into `GroundTruth`'s rigid-transform shape like pose and isotropic scale do, versus ones that don't, like gaussian surface noise) before starting on the topology-defects item above.
