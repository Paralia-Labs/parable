# CLAUDE.md

Rules for all code, docs, and commits in this repository. These rules override any conflicting default behavior.

## Git

- Commit only when the user explicitly asks for a commit.
- Never push. Never force-push, amend, rebase, or reset unless the user explicitly asks.
- Never add co-author, signature, or "generated with" lines to commits or pull requests.
- One logical change per commit.

### Commit message format

Conventional Commits 1.0.0 (https://www.conventionalcommits.org/en/v1.0.0/).

```
<type>(<scope>): <summary>

<body>

<footer>
```

- `type`: one of `feat`, `fix`, `refactor`, `perf`, `test`, `docs`, `build`, `ci`, `chore`, `style`, `revert`.
- `scope`: the top-level component or package changed, lowercase (`paradigm`, `website`, `viewer`, `geometry`). Omit when the change spans several components.
- `summary`: imperative mood, lowercase, no trailing period. Header line at most 72 characters.
- `body`: optional. One blank line after the header. Wrap at 72 characters. States what changed and why, not how.
- `footer`: optional. Breaking changes use `!` before the colon and a `BREAKING CHANGE: <description>` footer.

Example:

```
fix(paradigm): reject meshes with fewer than four vertices

Alignment divided by zero on degenerate input and returned NaN axes.
```

## Docstrings

### Python

Google style (https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings).

- Required on every module, public class, public function, and public method. Required on private functions with non-obvious logic.
- Summary: one line, at most 80 characters, third-person verb ("Computes", "Returns", "Builds"), ends with a period.
- `Args:` lists every parameter as `name: description`. Omit types; type hints carry them. State units (mm, rad, s).
- `Returns:` describes the returned value. Omit when the function returns `None`. Describe tuple elements in order.
- `Yields:` replaces `Returns:` for generators.
- `Raises:` lists exceptions that are part of the interface.
- Class docstrings describe what an instance represents. Public attributes go in `Attributes:`.
- Module docstrings: one line describing the module's contents.
- Optional detail after the summary: at most three lines, only for behavior a caller cannot infer from the signature.

```python
def fit_cap_sphere(points: np.ndarray, min_point_count: int = 20) -> CapFit | None:
    """Fits a sphere to the distal cap of an aligned residual-limb scan.

    Args:
        points: Scan vertices in the aligned frame, shape (N, 3), in mm.
        min_point_count: Minimum downward-facing points required for a fit.

    Returns:
        The fitted sphere, or None when too few points qualify.

    Raises:
        ValueError: If `points` is not shaped (N, 3).
    """
```

### JavaScript and TypeScript

JSDoc (https://google.github.io/styleguide/tsguide.html#jsdoc).

- Required on every exported function, class, and custom element.
- Same summary rule as Python.
- `@param name - description` for every parameter. `@returns` unless the return is `void`.
- In `.js` files, include types: `@param {number} radiusMm - ...`. In `.ts` files, omit types.

```js
/**
 * Maps a deviation value to an RGB color on the heatmap scale.
 * @param {number} deviationMm - Signed radial deviation in mm.
 * @param {number} rangeMm - Absolute value mapped to the scale ends.
 * @returns {[number, number, number]} RGB components in [0, 1].
 */
```

### Comments

- Names and docstrings document the code. Inline comments (`#`, `//`) are an exception.
- An inline comment is allowed only when the code cannot state the reason: a non-obvious constraint, a workaround for an external defect, or a citation for a formula. One line.
- When a comment describes what code does, rename a variable or extract a named function instead.
- No section-divider comments, commented-out code, or TODOs. Track open work in issues.
- No history: do not write "previously", "now", "no longer", "used to", "changed from". History belongs in git.

## Naming

Python: PEP 8 and Google Python Style Guide section 3.16 (https://google.github.io/styleguide/pyguide.html#316-naming).
JavaScript/TypeScript: Google TypeScript Style Guide, Naming (https://google.github.io/styleguide/tsguide.html#naming).

| Kind | Python | JS/TS |
|---|---|---|
| Module / file | `lower_with_under.py` | `kebab-case.js`; Astro components `PascalCase.astro`; Astro pages `kebab-case.astro` |
| Class, type, exception | `CapWords` | `UpperCamelCase` |
| Function, method | `lower_with_under` | `lowerCamelCase` |
| Variable, parameter, attribute | `lower_with_under` | `lowerCamelCase` |
| Constant | `CAPS_WITH_UNDER` | `CONSTANT_CASE` |
| Internal | `_leading_underscore` | not prefixed; do not export |

Rules:

- Names describe the value's meaning. Length scales with scope: a module-level name is longer than a three-line loop variable.
- No abbreviations. Do not drop letters from words (`msg`, `cfg`, `idx`, `pts`, `res`). Allowed exceptions: `id`, `api`, `url`, `http`, `json`, `io`, `sdf`, `pca`, `stl`, `obj`, `ply`, `3mf`.
- Single-letter names only for loop counters (`i`, `j`, `k`), caught exceptions (`e`), and file handles (`f`).
- Mathematical notation (`R`, `t`, `phi`) is allowed only inside a function that implements a cited formula, and the docstring names the source. Public names use words.
- Domain terms allowed as names: `U` (longitudinal station count), `V` (angular station count), `dR` (radial deviation, scan minus liner), `R` (radius grid).
- Units are suffixes: `_mm`, `_deg`, `_rad`, `_s`, `_ms`. Example: `cap_radius_mm`, `timeout_s`.
- Booleans start with `is_`, `has_`, `should_`, or `can_`.
- Functions are verb phrases (`build_liner`). Classes are nouns (`LinerResult`).
- Collections are plural nouns (`vertices`). Mappings are `<value>_by_<key>` (`mesh_by_name`).
- Counts are `<noun>_count`. Indices are `<noun>_index`.
- Do not encode the type in the name (`points_list`, `config_dict`).
- Acronyms: fully capitalized in Python class names (`HTTPClient`), treated as words in JS/TS (`HttpClient`).

## Prose

Applies to READMEs, docs, CLAUDE.md files, comments, docstrings, and commit bodies.

- Terse and direct. Use the fewest words that state the fact.
- Present tense. Describe current behavior only.
- Neutral tone. No first person, no addressing the reader, no encouragement.
- No idioms, metaphors, or figurative language ("source of truth", "under the hood", "out of the box", "first-class", "hexagon").
- No emphasis: no bold, no italics, no capitals for stress, no exclamation marks. Backticks mark identifiers, paths, and commands only.
- No filler or intensifiers: "just", "simply", "basically", "actually", "really", "deliberately", "genuinely", "note that", "it's worth noting".
- No hedging: state the fact or omit it.
- One fact in one place. Link to it instead of restating it.
- No measurements that go stale (benchmark timings, line counts). Put them in a script that reproduces them.
- Prefer lists and tables over paragraphs. Sentences at most 25 words.

### Document roles

- `README.md`: what the component is, how to install it, how to use it.
- `CLAUDE.md`: commands, rules, and constraints an editor needs before changing code.
- No changelogs or narrative history in either. Git holds history.

## Code

- Python code passes `ruff check` and `ruff format --check` before every commit. Configuration lives in each package's `pyproject.toml`.
- Do not suppress a lint rule inline (`# noqa`) without a comment stating why.
- No dead code, unused parameters, or compatibility shims. Delete them.
- No speculative abstraction. Add structure when a second real caller exists.
- One implementation of each behavior. Do not copy code between components to keep them in sync.

## Repository

Public package: synthetic limb scan generator and evaluation harness for paradigm. Overview and usage in `README.md`; contribution steps in `CONTRIBUTING.md`.

```bash
pip install -e ".[dev,platform]"
ruff check . && ruff format --check .
parable run --config examples/basic_run.yaml
parable viewer --run runs/dev_run
PARADIGM_BATCH_API_URL=http://localhost:8091 API_INTERNAL_SECRET=dev parable run --config <api-mode config>
API_INTERNAL_SECRET=dev uvicorn parable.io.api:app --port 8090
```

Constraints:

- `runners/paradigm_adapter.py` is the only module that calls paradigm, through `paralia_sdk`. No paradigm source is imported. The adapter never raises: transport errors return `failure_stage="adapter"`.
- `generators/openlimbtt/` holds CC BY-SA 4.0 data. Only `generators/openlimbtt_adapter.py` imports it.
- `generators/openlimbtt/model.py::reconstruct` converts the meter-scale model to mm. All downstream values assume mm.
- The clean limb is aligned with `align_mesh_to_world_z`, so ground truth starts at origin (0, 0, 0), axis (0, 0, 1). Only `perturbations/pose.py` changes ground truth. Scoring compares against `origin_after` and `axis_after`.
- `pipeline.py::run_config` draws six stage seeds per case from one `master_rng` in `CaseSeeds` field order. New stages append a seed; reordering changes every existing run.
- Perturbations are pure in-memory functions. `pipeline.py` owns all file I/O.
- The dR baseline is the posed mesh, before defects. It runs only in api mode with `save_intermediates` when any defect report is non-empty. Sweeps cache it by (shape seed, pose seed).
- Sweep replicates use `seed_index` = replicate slot, so all levels and perturbations share seeds per slot (`sweep_config.py::_seeds_for_slot`).
- `jobs.py::RunRegistry` holds all queue, progress, cancel, and delete logic for `viewer/server.py` and `io/api.py`. `run_requests.py` holds shared request validation. Neither transport inspects perturbation fields.
- `RunRegistry.delete` waits up to 15 s for a running job to finish its current case before removing the directory; cancellation is checked between cases only.
- Output file names, JSON keys, and manifest columns are read by `viewer/static/index.html` and the Paralia Website. Existing run directories must stay readable.
- `viewer/static/design-system/` is a copy of the Paralia monorepo `design-system/`. `viewer/static/index.html` is copied to the Paralia Website `vendor/parable/viewer/`.
- `.gitignore` ignores `*.stl`. Vendored data with an ignored extension needs an un-ignore rule; confirm with `git ls-files`.
- Thresholds in `aggregate.py::DEFAULT_THRESHOLDS` and `EvaluationConfig.dr_tolerance_mm` are assumed values, not clinical tolerances.
- `RunConfig` defaults `paradigm.sdf_backend` to "pysdf"; `SweepConfig` defaults it to "handrolled".
- The viewer UMAP chart positions cases by defect severities only. Adding PCA shape coefficients makes anatomy dominate the layout.
