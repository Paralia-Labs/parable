from __future__ import annotations

import ast
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Maps each sweepable perturbation (parable/sweep_config.py::PERTURBATION_FIELD_MAP)
# to the ONE metric its severity curve should plot. In a marginal sweep every
# other perturbation is held at zero/disabled, so rotation's origin_error_mm
# and translation's axis_error_degrees are structurally near-zero regardless
# of severity -- plotting both per perturbation would just show one
# degenerate curve and one real one. Every non-invertible perturbation plots
# dr_accuracy_pct, the ground-truth-relative accuracy score (see
# field_metrics.py).
PERTURBATION_METRIC: dict[str, str] = {
    "rotation": "axis_error_degrees",
    "translation": "origin_error_mm",
    "mesh_decimation": "dr_accuracy_pct",
    "mesh_hole_count": "dr_accuracy_pct",
    "mesh_hole_length": "dr_accuracy_pct",
    "mesh_duplicate_faces_count": "dr_accuracy_pct",
    "mesh_duplicate_faces_length": "dr_accuracy_pct",
    "gaussian_surface_noise": "dr_accuracy_pct",
}

METRIC_UNIT = {"axis_error_degrees": "deg", "origin_error_mm": "mm", "dr_accuracy_pct": "%"}
# "above" = higher is worse (crossing the threshold going up is a failure);
# "below" = lower is worse (dr_accuracy_pct crossing DOWN through the
# threshold is the failure direction).
METRIC_WORSE_DIRECTION = {"axis_error_degrees": "above", "origin_error_mm": "above", "dr_accuracy_pct": "below"}

# ASSUMED thresholds -- not sourced clinical/liner-fit tolerances. Mirrors
# the viewer's existing undocumented originPassMax/axisPassMax defaults; see
# parable/CLAUDE.md's "Validation metrics -- design", Open decisions.
DEFAULT_THRESHOLDS: dict[str, float] = {
    "axis_error_degrees": 5.0,
    "origin_error_mm": 5.0,
    "dr_accuracy_pct": 90.0,
}

# manifest.csv column -> the PERTURBATION_FIELD_MAP key it feeds. Every case
# (plain run or sweep, marginal or not) already has these columns written by
# the shared _run_one_case -- this is the single, authoritative source for
# "where does this case sit in perturbation-severity space," replacing the
# old sweep-only sweep_severity_json side-channel (which only recorded
# whichever one perturbation a marginal-sweep case swept, and didn't exist
# at all for a plain run).
_SCALAR_SEVERITY_COLUMNS: dict[str, str] = {
    "rotation_degrees": "rotation",
    "decimation_reduction": "mesh_decimation",
    "mesh_hole_count": "mesh_hole_count",
    "mesh_hole_max_length_mm": "mesh_hole_length",
    "mesh_duplicate_faces_count": "mesh_duplicate_faces_count",
    "mesh_duplicate_faces_max_length_mm": "mesh_duplicate_faces_length",
    "noise_sigma_mm": "gaussian_surface_noise",
}


def load_case_metrics(run_dir: Path, case_id: str) -> dict | None:
    path = run_dir / "cases" / case_id / "metrics.json"
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_case_ground_truth(run_dir: Path, case_id: str) -> dict | None:
    path = run_dir / "cases" / case_id / "case.json"
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        return json.load(f).get("ground_truth")


def _case_severities(row: dict) -> dict[str, float]:
    """Builds a full PERTURBATION_FIELD_MAP-keyed severities dict for one
    manifest row, straight from its own recorded per-perturbation columns --
    works identically for a plain run's case or a sweep's, and for a case
    where every perturbation varied together or just one did. A perturbation
    that was disabled for this case still gets an entry (0.0 / its
    unperturbed value), same as one that was enabled -- there's no "missing"
    axis, which is what lets the operating-envelope chart plot any case on
    the same fixed set of axes.

    translation is stored as a [x,y,z] list (pose.py's t.tolist()); its
    severity is the vector magnitude, matching the viewer's own
    translation_mm_magnitude = Math.hypot(...) computation so both sides
    agree on what "translation severity" means.
    """
    severities: dict[str, float] = {}
    for column, key in _SCALAR_SEVERITY_COLUMNS.items():
        val = row.get(column)
        severities[key] = float(val) if val not in (None, "") else 0.0
    raw_translation = row.get("translation_mm")
    if raw_translation not in (None, ""):
        vec = ast.literal_eval(raw_translation) if isinstance(raw_translation, str) else raw_translation
        severities["translation"] = math.sqrt(sum(v * v for v in vec))
    else:
        severities["translation"] = 0.0
    return severities


def load_run_manifest(run_dir: Path) -> list[dict]:
    """Reads manifest.csv, coerces numeric-looking columns back to
    float/bool, and attaches each row's full severities dict (see
    _case_severities). Works for any run -- a plain RunConfig run's rows
    have no sweep_perturbation value (empty string), a sweep's do; both get
    the same severities treatment."""
    path = run_dir / "manifest.csv"
    if not path.exists():
        return []
    rows = []
    with path.open("r", newline="", encoding="utf-8") as f:
        for raw in csv.DictReader(f):
            row: dict[str, Any] = dict(raw)
            row["severities"] = _case_severities(row)
            for key in ("success", "cap_detected", "repeat_bitwise_identical"):
                if row.get(key) in ("True", "False"):
                    row[key] = row[key] == "True"
                elif row.get(key) == "":
                    row[key] = None
            for key in (
                "origin_error_mm", "axis_error_degrees", "runtime_seconds",
                "dr_rms_mm", "dr_max_abs_mm", "dr_p95_abs_mm", "dr_accuracy_pct",
                "dr_spatial_distal_mm", "dr_spatial_shaft_mm", "dr_spatial_proximal_mm",
                "repeat_max_abs_diff_mm",
            ):
                val = row.get(key)
                row[key] = float(val) if val not in (None, "") else None
            rows.append(row)
    return rows


def clopper_pearson_upper(k: int, n: int, alpha: float = 0.05) -> float | None:
    """95% (default) upper confidence bound on the true 'bad' rate given k
    bad observations out of n. k=0 uses the exact closed form
    (1 - alpha**(1/n)) -- the rule-of-three-style bound already cited in
    parable/CLAUDE.md and CS02.2 (n=10, k=0 -> ~25.9%, "~26%"). k>0 uses the
    Wilson score interval's upper bound (closed-form, no incomplete-beta /
    scipy dependency) -- adequate for a diagnostic bound, not a regulatory
    one."""
    if n == 0:
        return None
    if k == 0:
        return 1.0 - alpha ** (1.0 / n)
    z = 1.959963984540054  # z_{0.975}, i.e. the 95% two-sided normal quantile
    p_hat = k / n
    denom = 1 + z * z / n
    center = p_hat + z * z / (2 * n)
    margin = z * math.sqrt(p_hat * (1 - p_hat) / n + z * z / (4 * n * n))
    return min(1.0, (center + margin) / denom)


def _mean_se(values: list[float]) -> tuple[float | None, float | None]:
    n = len(values)
    if n == 0:
        return None, None
    mean = sum(values) / n
    if n == 1:
        return mean, None
    variance = sum((v - mean) ** 2 for v in values) / (n - 1)
    return mean, math.sqrt(variance / n)


def compute_level_stats(rows: list[dict], perturbation: str, metric: str, threshold: float,
                        direction: str) -> list[dict]:
    by_level: dict[float, list[dict]] = {}
    for row in rows:
        if row.get("sweep_perturbation") != perturbation:
            continue
        level = row["severities"].get(perturbation)
        if level is None:
            continue
        by_level.setdefault(level, []).append(row)

    levels_out = []
    for level in sorted(by_level):
        level_rows = by_level[level]
        n = len(level_rows)
        success_rows = [r for r in level_rows if r.get("success")]
        n_success = len(success_rows)
        values = [r[metric] for r in success_rows if r.get(metric) is not None]
        mean, se = _mean_se(values)

        if direction == "above":
            n_bad = sum(1 for v in values if v >= threshold)
        else:
            n_bad = sum(1 for v in values if v < threshold)
        pass_rate = (len(values) - n_bad) / len(values) if values else None
        rule_of_three_upper_bound = clopper_pearson_upper(n_bad, len(values)) if values else None

        cap_values = [r.get("cap_detected") for r in level_rows if r.get("cap_detected") is not None]
        cap_rate = (sum(1 for c in cap_values if c) / len(cap_values)) if cap_values else None

        levels_out.append({
            "severity_value": level, "n": n, "n_success": n_success,
            "metric_mean": mean, "metric_se": se, "metric_values": values,
            "pass_rate": pass_rate, "pass_rate_n": len(values),
            "rule_of_three_upper_bound": rule_of_three_upper_bound,
            "cap_detected_rate": cap_rate,
        })
    return levels_out


def detect_threshold_crossing(levels: list[dict], threshold: float, direction: str) -> float | None:
    """First severity level (by ascending severity_value) whose metric_mean
    crosses the threshold in the "worse" direction. Returns None if no level
    crosses it (including when there's no data)."""
    for level in levels:
        mean = level["metric_mean"]
        if mean is None:
            continue
        if direction == "above" and mean >= threshold:
            return level["severity_value"]
        if direction == "below" and mean < threshold:
            return level["severity_value"]
    return None


def build_cases(rows: list[dict], run_dir: Path) -> list[dict]:
    """Flat list of every case -- the UMAP mesh-similarity chart's data
    source. Not grouped or filtered by run type: a plain run's fully-
    randomized-every-perturbation case and a marginal sweep's single-
    perturbation case are both just cases, each a point in the same fixed
    severity space (see _case_severities), plus its own shape_pca_coefficients
    (the case's underlying anatomy, read from case.json -- unlike every
    other field here, this isn't in manifest.csv). Every case gets an entry
    regardless of whether it has a dr_accuracy_pct: chart *position* comes
    from shape+severities alone, never from the accuracy score -- only the
    chart's *color* needs that, and falls back to origin/axis error client-
    side when it's absent (e.g. a rotation/translation-only marginal-sweep
    case, or a mode="stub" case)."""
    cases = []
    for row in rows:
        ground_truth = load_case_ground_truth(run_dir, row["case_id"]) or {}
        scale_factor = row.get("scale_factor")
        cases.append({
            "case_id": row["case_id"],
            "severities": row["severities"],
            "scale_factor": float(scale_factor) if scale_factor not in (None, "") else None,
            "shape_pca_coefficients": ground_truth.get("shape_pca_coefficients"),
            "dr_accuracy_pct": row.get("dr_accuracy_pct"),
            "dr_rms_mm": row.get("dr_rms_mm"),
            "origin_error_mm": row.get("origin_error_mm"),
            "axis_error_degrees": row.get("axis_error_degrees"),
            "success": row.get("success"),
            "cap_detected": row.get("cap_detected"),
            "failure_stage": row.get("failure_stage") or None,
        })
    return cases


def build_aggregate(run_dir: Path, thresholds: dict[str, float] | None = None) -> dict:
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    run_meta_path = run_dir / "run_meta.json"
    run_meta = json.loads(run_meta_path.read_text(encoding="utf-8")) if run_meta_path.exists() else {}
    is_sweep = bool(run_meta.get("is_sweep"))

    rows = load_run_manifest(run_dir)

    perturbations_out = {}
    if is_sweep:
        for perturbation in run_meta.get("sweep_perturbations", []):
            metric = PERTURBATION_METRIC.get(perturbation)
            if metric is None:
                continue
            direction = METRIC_WORSE_DIRECTION[metric]
            threshold = thresholds[metric]
            levels = compute_level_stats(rows, perturbation, metric, threshold, direction)
            perturbations_out[perturbation] = {
                "metric": metric, "unit": METRIC_UNIT[metric], "worse_direction": direction,
                "levels": levels,
                "threshold_crossing_severity": detect_threshold_crossing(levels, threshold, direction),
                "threshold_crossing_basis": "mean",
            }

    return {
        "run_id": run_meta.get("run_id", run_dir.name),
        "is_sweep": is_sweep,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "thresholds": thresholds,
        "perturbations": perturbations_out,
        "cases": build_cases(rows, run_dir),
    }


def write_aggregate(run_dir: Path, thresholds: dict[str, float] | None = None) -> Path:
    """Writes runs/<run_id>/aggregate.json for any run -- plain or sweep.
    Safe to call unconditionally, including before any cases exist yet or
    when none have a scored dr_accuracy_pct (e.g. mode="stub"): `cases`
    and, for a non-sweep run, `perturbations` just come back empty."""
    aggregate = build_aggregate(run_dir, thresholds)
    out_path = run_dir / "aggregate.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(aggregate, f, indent=2)
    return out_path
