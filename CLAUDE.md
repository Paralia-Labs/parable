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

# Review runs in the browser (Run overview -> Case grid -> Case detail),
# with a tab per open run and a "+ Generate a run" form — no existing run
# needed, --run/--config just pick which one opens as the first tab
parable viewer
parable viewer --run runs/dev_run
parable viewer --config examples/basic_run.yaml

# Run the hosted API locally (same RunRegistry as `parable viewer`, FastAPI
# transport instead of stdlib http.server — this is what's deployed to
# Railway, not something you'd normally run yourself locally)
pip install fastapi "uvicorn[standard]"
API_INTERNAL_SECRET=dev uvicorn parable.io.api:app --reload --port 8090
```

There are no automated tests in this repo yet, and no linter/formatter configured.

## Architecture

Parable is a synthetic-test-data harness for the sibling `paradigm` project — it exists to generate cases with **known ground truth** (true origin, true axis, the exact PCA shape coefficients used) so paradigm's recovered values can be scored against something real, instead of eyeballing unlabeled patient scans. See the root `README.md` for the full data-flow diagram; the short version: generate a clean limb → perturb its pose → run paradigm → compare paradigm's recovered origin/axis against the perturbation's known ground truth → write everything to a per-case directory + a `manifest.csv` row.

**`runners/paradigm_adapter.py` is the only file that imports `paradigm.api`** — every other module in this codebase is paradigm-agnostic. If you need something from paradigm, it goes through this file, and only through `paradigm.api` (never `paradigm.core`/`paradigm.io` — those are paradigm's internals and may change shape). `mode="stub"` (the config default) is not legacy scaffolding — it's the only way to exercise the rest of the harness (generation, perturbation, ground truth, manifest writing) on a machine where paradigm's `pysdf` dependency can't build (e.g. Windows without Docker); `mode="api"` genuinely calls into paradigm and, on such a machine, every case just lands as `success=False, failure_stage="sdf"` in the manifest rather than crashing, since `paradigm.api` never raises.

**`generators/openlimbtt/` is a license-sandboxed subpackage** — it contains OpenLimbTT-derived code and vendored data (a mean-shape STL, a PCA component matrix, a linear regression model) under CC BY-SA 4.0, scoped by its own `LICENSE`/`NOTICE.md`. That license does **not** apply to the rest of this repository. `generators/openlimbtt_adapter.py` (outside the sandbox) is the only file elsewhere that imports into it — don't add other code inside `generators/openlimbtt/`, and don't import from it anywhere except that one adapter file. The reconstruction math there fixed two real bugs found in the original OpenLimbTT script during porting (see the module docstring in `generators/openlimbtt/model.py`) — if you ever re-port from upstream, re-check for both.

**Ground truth flows through, not around, the pipeline**: `types.py::GroundTruth` starts as the identity (`origin_before=(0,0,0)`, `axis_before=(0,0,1)` — true by construction, since `openlimbtt/model.py` aligns its output through paradigm's own `align_mesh_to_world_z` rather than asserting an axis convention) and gets updated by `perturbations/pose.py` with the *actual* applied rotation/translation (`origin_after`/`axis_after`/`transform_matrix_4x4`), plus the sampled `shape_pca_coefficients`. `evaluation/metrics.py` compares paradigm's recovered values against `origin_after`/`axis_after`, not the pre-perturbation identity — get this backwards and every metric is meaningless.

**Case identity vs. run identity**: each case gets an independent `shape_seed` and `pose_seed`, both derived from one `base_seed` via a single `np.random.default_rng` in `cli.py` — this is what makes a full run reproducible end to end. Don't introduce a second unseeded RNG anywhere in the generation/perturbation path.

The bigger future scope (defect-injection recipes beyond pose, per-pipeline-stage evaluation metrics) is documented in the root `README.md`'s "Where this is headed" section — none of it is built yet; don't assume `config.py`/`types.py` already support it beyond the fields that are actually there.

## Adding a new perturbation type

Today there's exactly one perturbation function, `perturbations/pose.py::apply_pose_perturbation`, handling both rotation and translation together (both are rigid transforms, composed into one `R`/`t` pair, applied to the mesh in one matrix multiply). Adding another perturbation touches several files — here's the actual list, traced through the current code, not a guess:

1. **`config.py`** — add a new `XConfig(BaseModel)` (mirror `RotationConfig`/`TranslationConfig`: an `enabled: bool` plus whatever magnitude/range params it needs), and a field for it on `PerturbationConfig`.
2. **`perturbations/`** — either extend `apply_pose_perturbation` (if the new perturbation is *also* a rigid transform that composes cleanly into the existing `R`/`t` — e.g. a scale factor could multiply into the same matrix math) or add a new function/module (if it isn't — e.g. mesh-integrity defects like non-manifold edges or orphan fragments don't compose into a rotation/translation matrix at all, they mutate the mesh's actual topology). **This is the real fork to make deliberately, not by default**: `types.py::GroundTruth`'s `origin_after`/`axis_after`/`transform_matrix_4x4` only make sense for rigid-transform-shaped perturbations. A defect-injection perturbation needs its own ground-truth concept (an explicit recipe, e.g. `{"rim_tilt_degrees": 8, "orphan_fragments": 3}`) — don't force it into the origin/axis shape just because that's what's there today. This is exactly the "per-stage evaluation" fork the root `README.md`'s "Where this is headed" section already anticipates.
3. **`cli.py::_run_one_case`** — the manifest row dict has hardcoded keys (`rotation_degrees`, `translation_mm`, pulled from `defect_report.get(...)`). A new perturbation type needs its own key(s) added here — this is a `manifest.csv` schema change, additive only (nothing currently reads the manifest by strict schema; both viewer transports and `storage/io.py::append_manifest_row` are already generic to whatever keys are in the row dict).
4. **`evaluation/metrics.py`** — only needs to change if the new perturbation should affect *scoring*, not just be recorded. Today's `evaluate_pose_recovery` only ever compares against `origin_after`/`axis_after` — a rigid-transform-composable perturbation (e.g. scale) automatically gets scored correctly once its effect is baked into `R`/`t`; a defect-injection perturbation likely needs a wholly new metric (did the algorithm still succeed despite non-manifold input?), not a change to this function.
5. **`viewer/index.html`** — four separate spots, all client-side, all in this one file:
   - `normalizeRow()` — parse the new manifest column(s).
   - The generate form (`#generate-form` markup + `buildRunConfigFromForm()`) — new fields to configure it.
   - Grid filters/sort (`#controls-grid`'s sliders + `applyFilters`/`applySort`'s comparator maps + the sort `<select>`'s options) — if it's the kind of thing you'd want to filter/sort case-grid by.
   - Case detail's "Defect report" section (`renderDetailSections`) — reads `defect_report`'s keys directly (`dr.rotation_degrees`, `dr.rotation_axis`, `dr.translation_mm`), each conditional on the key being present. Add a new conditional block, don't assume the dict always has every key — it's genuinely partial depending on which perturbations were enabled for that run.

**What does *not* need to change**: `jobs.py::RunRegistry`, `viewer/server.py`, `io/api.py`, and `storage/io.py` are all perturbation-agnostic by design — they pass a `RunConfig`-shaped dict through pydantic validation and hand it to `run_config()` without ever inspecting perturbation-specific fields. If you find yourself editing any of those four for a new perturbation type, that's a sign the change has leaked somewhere it shouldn't have.

**Review viewer** (`viewer/`, served by `parable viewer`): a 3-level app (Run overview → Case grid → Case detail) with a tab per open run, pure client-side vanilla JS + Three.js. Two additive fields exist purely to support it: `manifest.csv`'s `runtime_seconds` column, and a `run_meta.json` sidecar (`paradigm_mode`, written once per run) — neither is read by anything in the generation/evaluation pipeline itself. Status classification (pass/near-threshold/fail/stub) lives entirely in the viewer's JS, not in Python. Stub-mode runs and harness-level failures (`failure_stage == "harness"`, no case directory written at all) are excluded from overview statistics since they aren't real algorithm performance.

## Web backend (generation from the browser, local + hosted)

Generation is triggerable from the browser as well as the CLI. One shared implementation, two transports, mirroring exactly how paradigm splits `io/devserver.py` (local) from `io/api.py` (hosted) over one `io/service.py`:

- **`cli.py::run_config(cfg, on_progress=None, should_cancel=None) -> Path`** is the extracted core generate→perturb→paradigm→evaluate loop. `run()` (the CLI entrypoint, loads a YAML config) is now a thin wrapper around it. `on_progress(completed, total, case_id)` fires after every case; `should_cancel()` is polled once *before* each case starts (not mid-case — see the delete()/race note below). This is what lets a live job queue drive the exact same generation code the CLI does, without a YAML file on disk.
- **`jobs.py::RunRegistry`** is the *only* place job queueing/progress/cancellation/deletion lives — both transports below wrap it unchanged; never re-implement any of this logic in either transport. One background worker thread drains an internal queue one job at a time (one generation at a time, everyone else queues — mirrors paradigm's single `asyncio.Lock()` compute-serialization). Bound to one `output_root` per registry instance (a directory of run subfolders, each containing `manifest.csv`/`run_meta.json`/`cases/*`).
- **`viewer/server.py`** — local devserver (stdlib `http.server`, no new dependency). Serves the viewer app at `/`, a run's data at `/data/<run_id>/<path>` (**note the `<run_id>` segment** — this used to be a single fixed `/data/<path>` before multi-run support existed), and the API below at `/api/*`. `RunRegistry`'s `output_root` is `runs/` by default, or whatever `--run <path>`/`--config <path>` resolves to the *parent* of (those flags only pick which run opens as the first tab — the server still lists/generates against the whole `output_root`).
- **`io/api.py`** — hosted FastAPI transport, mirrors `paradigm/paradigm/io/api.py`'s shape exactly: shared-secret auth (`X-Internal-Secret` header checked against `API_INTERNAL_SECRET` env var, `secrets.compare_digest`), CORS restricted to `ALLOWED_ORIGINS`, `docs_url=None`. Same `RunRegistry`, just FastAPI routing instead of stdlib `http.server`, and `output_root` is an ephemeral scratch directory (`PARABLE_RUNS_DIR` env var, defaults to a temp dir) instead of `runs/`.

**API surface** (identical shape on both transports — local paths shown; `io/api.py` uses the same paths without the leading `/api` since it's a dedicated service, not sharing an origin with static files):

| Local (`server.py`) | Hosted (`io/api.py`) | What |
|---|---|---|
| `GET /api/initial-run` | *(n/a — local-only concept)* | which run_id, if any, `--run`/`--config` resolved to open as the first tab |
| `GET /api/runs` | `GET /runs` | list all runs (on-disk + in-flight), each `{run_id, status, completed, total, current_case, error, paradigm_mode, created_at}` |
| `POST /api/runs` | `POST /runs` | body = partial `RunConfig` JSON (see `config.py`); enqueues, returns `{run_id}` immediately — **never blocks**, even for a multi-minute `mode="api"` run |
| `GET /api/runs/<id>/status` | `GET /runs/<id>/status` | poll target for progress (the viewer polls every ~1.5s while queued/running) |
| `POST /api/runs/<id>/cancel` | `POST /runs/<id>/cancel` | sets a flag `run_config()`'s `should_cancel()` picks up before the next case |
| `DELETE /api/runs/<id>` | `DELETE /runs/<id>` | see the race note below before touching this |
| `GET /api/runs/<id>/data/<path>` (i.e. `/data/<id>/<path>`) | `GET /runs/<id>/data/<path>` | `.csv`/`.json`/`.stl` only, path-containment checked — this is what the viewer's `fetch()`/`STLLoader` calls hit |

**Hosted deployment**: its own Railway *service*, inside paradigm's existing Railway *project* — deliberately **not** merged into paradigm's own service. Paradigm's `/run` serializes all compute behind one global lock; parable generation can run many minutes (especially real `mode="api"` with pysdf), which would stall paradigm's live heatmap viewer for anyone using it concurrently if they shared a process. See `parable/README.md`'s "Hosted deployment" section for the exact Railway/Vercel setup steps (a few account-level clicks, not a from-scratch build — reuses paradigm's project-level `API_INTERNAL_SECRET`/`ALLOWED_ORIGINS` shared variables). **Confirmed working end-to-end** on `paralia.io/apps/parable`: generate (both `stub` and real `mode="api"`), live progress, thumbnails, case detail, multi-tab, cancel, close — this isn't a theoretical design, it's been exercised live. The three real bugs it took to get there (private-repo git clone, `railway.toml` location, the gitignored vendor asset below) are each documented at the point they'd bite again.

**This service's Railway Root Directory is `06_Code/paralia`, not `06_Code/paralia/parable`** (Dockerfile Path is set separately, to `parable/Dockerfile`) — `Dockerfile` needs `paradigm/` visible as a build-context sibling so it can `COPY` paradigm's source and `pip install` it from that local path. The first version of this Dockerfile instead tried `pip install "paradigm[sdf] @ git+https://github.com/kotegc/Paralia.git#subdirectory=06_Code/paralia/paradigm"` and failed in production: `kotegc/Paralia` is a **private** repo, and that `pip`-driven git clone has no credentials of its own inside the Docker build (`fatal: could not read Username for 'https://github.com'`) — Railway's own GitHub integration had already checked the repo out once, with proper auth, and the fix is to reuse that checkout via `COPY` instead of asking `pip` to redundantly re-clone the same private repo without auth. If you ever need to add another cross-directory dependency to this Dockerfile, this is the pattern to follow — not a second git URL.

**`06_Code/paralia/railway.toml` (not inside `parable/`) belongs to this service** — Railway auto-discovers `railway.toml` *at whatever Root Directory is currently set to*, so the file has to live at the same level as that setting, not at the Dockerfile's own directory. This bit twice in a row while first standing this up: Root Directory got updated without moving the file (so it stayed undiscovered at the old location, and Railway silently fell back to its own auto-detect builder, "railpack," which fails on a directory holding several unrelated projects). If Root Directory ever changes again, move this file with it in the same commit.

**Any new vendored binary asset needs an explicit `.gitignore` un-ignore rule, checked before you assume it's committed.** The repo-wide `.gitignore` (at the actual repo root, `PAR-2026_PARALIA/.gitignore`) has a blanket `*.stl`/`*.obj`/`*.ply`/etc. rule meant for this CAD-project-template's design files (and, within parable specifically, for *generated* per-run output like `runs/*/cases/*/perturbed_mesh.stl`) — it doesn't distinguish those from vendored *input* data that happens to share an extension. `generators/openlimbtt/data/Mean-Limb.stl` hit exactly this: it was gitignored, so it was never actually committed, and every local dev/test session worked fine anyway because the file was already sitting on disk from before the rule mattered — only a real fresh `git clone` (Railway's deploy) exposed it, as a 100%-reproducible `ENOENT` on every single case. If a new perturbation vendors its own reference data (another mesh, a lookup table, anything with an extension in that blanket-ignore list), add a matching `!06_Code/paralia/parable/parable/generators/.../<file-or-pattern>` line to `.gitignore` (see the existing entries there for the exact pattern) and confirm with `git ls-files -- <path>` that it's actually tracked — don't just trust that it exists locally.

**`requirements.txt`'s `scikit-learn` is unpinned**, and the vendored `LR.pkl` was pickled with an older scikit-learn version than whatever gets installed fresh (confirmed on the hosted deploy: `InconsistentVersionWarning: ... version 1.4.2 when using version 1.9.0`). So far this is only a warning, not a failure — generation completes fine — but scikit-learn's own docs are explicit that this is an unsupported/best-effort compatibility path, not a guarantee across arbitrary version gaps. If a future scikit-learn release ever turns this into a hard error, pin the version in `requirements.txt` (1.9.0 is confirmed working) rather than trying to re-train/re-pickle `LR.pkl` — that model is OpenLimbTT's vendored artifact, not something this repo owns the training pipeline for.

**On the Website side** (`Website/src/pages/api/parable/*.ts`): thin Clerk-gated proxies, same `X-Internal-Secret` pattern as `api/run.ts`/`api/ducky.ts` already use for paradigm — the browser never talks to the Railway service directly. `Website/src/pages/apps/parable.ts` injects `window.__PARABLE_HOSTED__ = true` into the served HTML (via a `wireViewerRoute` fetchRewrite keyed off the `<title>` tag); the viewer's `createBackendClient()` in `viewer/index.html` is the one seam that reads this flag and switches between hitting `/api/*`+`/data/<id>/...` (local) or `/api/parable/*` (hosted, Website-proxied) — everything else in the viewer is unaware which mode it's in. See `Website/CLAUDE.md` for the embedding/proxy pattern in more detail.

**Ephemeral, ok to lose on restart, no per-user isolation** — deliberate, matching paradigm's own in-memory `_uploads` dict precedent, not a gap to silently "fix": no persistent volume, no database, and every authenticated user shares one pool of runs. A future move to real persistence or per-user scoping is a product decision, not a bug.

**`RunRegistry.delete()`'s race with an in-flight worker** — `should_cancel()` is only checked *between* cases, so a naive delete (cancel flag + immediate `rmtree`) can have the worker finish its current case and write new files into the directory *after* it was "successfully" deleted, resurrecting a corrupt partial run. Fix: `delete()` sets the cancel flag, then — only if the job is actually `"running"` — blocks (bounded, 15s) on a per-job `threading.Event` the worker sets in a `finally` block when it fully exits, *before* attempting `rmtree`. Best-effort past that timeout (e.g. a single slow `mode="api"` case), not a hard guarantee. If you ever touch this method, re-verify with a rapid create+delete-while-running loop (a handful of iterations is enough to reproduce the race if it regresses) — it's exactly the kind of bug that looks fine on a single manual test and only shows up under load.
