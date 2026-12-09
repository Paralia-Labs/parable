"""Run-level aggregate: severity curves per swept perturbation and a flat case list."""

from __future__ import annotations

import ast
import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PERTURBATION_METRIC: dict[str, str] = {
    "rotation": "axis_error_degrees",
    "translation": "origin_error_mm",
    "mesh_decimation": "dr_accuracy_pct",
    "mesh_discontinuity_count": "dr_accuracy_pct",
    "mesh_discontinuity_length": "dr_accuracy_pct",
    "mesh_duplicate_boundary_count": "dr_accuracy_pct",
    "mesh_duplicate_boundary_length": "dr_accuracy_pct",
    "gaussian_surface_noise": "dr_accuracy_pct",
}

METRIC_UNIT = {"axis_error_degrees": "deg", "origin_error_mm": "mm", "dr_accuracy_pct": "%"}

# "above": values at or above the threshold fail. "below": values below it fail.
METRIC_WORSE_DIRECTION = {
    "axis_error_degrees": "above",
    "origin_error_mm": "above",
    "dr_accuracy_pct": "below",
}

# Assumed values, not sourced clinical tolerances.
DEFAULT_THRESHOLDS: dict[str, float] = {
    "axis_error_degrees": 5.0,
    "origin_error_mm": 5.0,
    "dr_accuracy_pct": 90.0,
}

_SEVERITY_KEY_BY_COLUMN: dict[str, str] = {
    "rotation_degrees": "rotation",
    "decimation_reduction": "mesh_decimation",
    "mesh_discontinuity_count": "mesh_discontinuity_count",
    "mesh_discontinuity_avg_length_mm": "mesh_discontinuity_length",
    "mesh_duplicate_boundary_count": "mesh_duplicate_boundary_count",
    "mesh_duplicate_boundary_avg_length_mm": "mesh_duplicate_boundary_length",
    "noise_sigma_mm": "gaussian_surface_noise",
}

_BOOLEAN_COLUMNS = ("success", "cap_detected", "repeat_bitwise_identical")
_FLOAT_COLUMNS = (
    "origin_error_mm",
    "axis_error_degrees",
    "runtime_seconds",
    "dr_rms_mm",
    "dr_max_abs_mm",
    "dr_p95_abs_mm",
    "dr_accuracy_pct",
    "dr_spatial_distal_mm",
    "dr_spatial_shaft_mm",
    "dr_spatial_proximal_mm",
    "repeat_max_abs_diff_mm",
)

_Z_975 = 1.959963984540054


def load_case_ground_truth(run_dir: Path, case_id: str) -> dict | None:
    """Returns the `ground_truth` object of a case's case.json, or None when absent."""
    path = run_dir / "cases" / case_id / "case.json"
    if not path.exists():
        return None
    with path.open("r", encoding="utf-8") as f:
        return json.load(f).get("ground_truth")


def _case_severities(row: dict) -> dict[str, float]:
    """Reads the severity of every perturbation from a manifest row.

    Disabled perturbations get 0. Translation severity is the vector magnitude.

    Args:
        row: Manifest row as strings.

    Returns:
        Severity per PERTURBATION_FIELD_MAP key.
    """
    severities: dict[str, float] = {}
    for column, key in _SEVERITY_KEY_BY_COLUMN.items():
        value = row.get(column)
        severities[key] = float(value) if value not in (None, "") else 0.0
    raw_translation = row.get("translation_mm")
    if raw_translation not in (None, ""):
        translation = (
            ast.literal_eval(raw_translation)
            if isinstance(raw_translation, str)
            else raw_translation
        )
        severities["translation"] = math.sqrt(
            sum(component * component for component in translation)
        )
    else:
        severities["translation"] = 0.0
    return severities


def load_run_manifest(run_dir: Path) -> list[dict]:
    """Reads manifest.csv with typed values and a `severities` dict per row.

    Args:
        run_dir: Run directory.

    Returns:
        One dict per case; empty when the manifest does not exist.
    """
    path = run_dir / "manifest.csv"
    if not path.exists():
        return []
    rows = []
    with path.open("r", newline="", encoding="utf-8") as f:
        for raw_row in csv.DictReader(f):
            row: dict[str, Any] = dict(raw_row)
            row["severities"] = _case_severities(row)
            for key in _BOOLEAN_COLUMNS:
                if row.get(key) in ("True", "False"):
                    row[key] = row[key] == "True"
                elif row.get(key) == "":
                    row[key] = None
            for key in _FLOAT_COLUMNS:
                value = row.get(key)
                row[key] = float(value) if value not in (None, "") else None
            rows.append(row)
    return rows


def failure_rate_upper_bound(
    failure_count: int, sample_count: int, alpha: float = 0.05
) -> float | None:
    """Returns an upper confidence bound on the true failure rate.

    With no failures, uses the exact bound 1 - alpha^(1/n). Otherwise uses the
    Wilson score interval upper bound at 95%.

    Args:
        failure_count: Observed failures.
        sample_count: Observations.
        alpha: Significance level of the zero-failure bound.

    Returns:
        The bound in [0, 1], or None when there are no observations.
    """
    if sample_count == 0:
        return None
    if failure_count == 0:
        return 1.0 - alpha ** (1.0 / sample_count)
    failure_rate = failure_count / sample_count
    denominator = 1 + _Z_975 * _Z_975 / sample_count
    center = failure_rate + _Z_975 * _Z_975 / (2 * sample_count)
    margin = _Z_975 * math.sqrt(
        failure_rate * (1 - failure_rate) / sample_count
        + _Z_975 * _Z_975 / (4 * sample_count * sample_count)
    )
    return min(1.0, (center + margin) / denominator)


def _mean_and_standard_error(values: list[float]) -> tuple[float | None, float | None]:
    """Returns the mean and its standard error; the error is None for one value."""
    count = len(values)
    if count == 0:
        return None, None
    mean = sum(values) / count
    if count == 1:
        return mean, None
    variance = sum((value - mean) ** 2 for value in values) / (count - 1)
    return mean, math.sqrt(variance / count)


def compute_level_stats(
    rows: list[dict], perturbation: str, metric: str, threshold: float, direction: str
) -> list[dict]:
    """Summarizes a metric per severity level of one swept perturbation.

    Args:
        rows: Manifest rows.
        perturbation: Sweep name.
        metric: Manifest column to summarize over successful cases.
        threshold: Pass threshold.
        direction: "above" or "below"; see METRIC_WORSE_DIRECTION.

    Returns:
        One dict per level in ascending order, with counts, mean, standard
        error, pass rate, failure-rate upper bound, and cap detection rate.
    """
    rows_by_level: dict[float, list[dict]] = {}
    for row in rows:
        if row.get("sweep_perturbation") != perturbation:
            continue
        level = row["severities"].get(perturbation)
        if level is None:
            continue
        rows_by_level.setdefault(level, []).append(row)

    level_stats = []
    for level in sorted(rows_by_level):
        level_rows = rows_by_level[level]
        successful_rows = [row for row in level_rows if row.get("success")]
        values = [row[metric] for row in successful_rows if row.get(metric) is not None]
        mean, standard_error = _mean_and_standard_error(values)
        if direction == "above":
            failure_count = sum(1 for value in values if value >= threshold)
        else:
            failure_count = sum(1 for value in values if value < threshold)
        cap_flags = [
            row.get("cap_detected") for row in level_rows if row.get("cap_detected") is not None
        ]
        level_stats.append(
            {
                "severity_value": level,
                "n": len(level_rows),
                "n_success": len(successful_rows),
                "metric_mean": mean,
                "metric_se": standard_error,
                "metric_values": values,
                "pass_rate": (len(values) - failure_count) / len(values) if values else None,
                "pass_rate_n": len(values),
                "rule_of_three_upper_bound": (
                    failure_rate_upper_bound(failure_count, len(values)) if values else None
                ),
                "cap_detected_rate": (
                    sum(1 for flag in cap_flags if flag) / len(cap_flags) if cap_flags else None
                ),
            }
        )
    return level_stats


def detect_threshold_crossing(levels: list[dict], threshold: float, direction: str) -> float | None:
    """Returns the first severity whose mean metric fails the threshold, or None."""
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
    """Lists every case with its severities, shape coefficients, and scores.

    Args:
        rows: Manifest rows.
        run_dir: Run directory, for reading case.json.

    Returns:
        One dict per case.
    """
    cases = []
    for row in rows:
        ground_truth = load_case_ground_truth(run_dir, row["case_id"]) or {}
        cases.append(
            {
                "case_id": row["case_id"],
                "severities": row["severities"],
                "shape_pca_coefficients": ground_truth.get("shape_pca_coefficients"),
                "dr_accuracy_pct": row.get("dr_accuracy_pct"),
                "dr_rms_mm": row.get("dr_rms_mm"),
                "origin_error_mm": row.get("origin_error_mm"),
                "axis_error_degrees": row.get("axis_error_degrees"),
                "success": row.get("success"),
                "cap_detected": row.get("cap_detected"),
                "failure_stage": row.get("failure_stage") or None,
            }
        )
    return cases


def build_aggregate(run_dir: Path, thresholds: dict[str, float] | None = None) -> dict:
    """Builds the aggregate of a run.

    Args:
        run_dir: Run directory.
        thresholds: Overrides of DEFAULT_THRESHOLDS.

    Returns:
        Run metadata, thresholds, per-perturbation severity curves (sweeps
        only), and the case list.
    """
    thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    run_meta_path = run_dir / "run_meta.json"
    run_meta = (
        json.loads(run_meta_path.read_text(encoding="utf-8")) if run_meta_path.exists() else {}
    )
    is_sweep = bool(run_meta.get("is_sweep"))
    rows = load_run_manifest(run_dir)

    curves_by_perturbation = {}
    if is_sweep:
        for perturbation in run_meta.get("sweep_perturbations", []):
            metric = PERTURBATION_METRIC.get(perturbation)
            if metric is None:
                continue
            direction = METRIC_WORSE_DIRECTION[metric]
            threshold = thresholds[metric]
            levels = compute_level_stats(rows, perturbation, metric, threshold, direction)
            curves_by_perturbation[perturbation] = {
                "metric": metric,
                "unit": METRIC_UNIT[metric],
                "worse_direction": direction,
                "levels": levels,
                "threshold_crossing_severity": detect_threshold_crossing(
                    levels, threshold, direction
                ),
                "threshold_crossing_basis": "mean",
            }

    return {
        "run_id": run_meta.get("run_id", run_dir.name),
        "is_sweep": is_sweep,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "thresholds": thresholds,
        "perturbations": curves_by_perturbation,
        "cases": build_cases(rows, run_dir),
    }


def write_aggregate(run_dir: Path, thresholds: dict[str, float] | None = None) -> Path:
    """Writes aggregate.json to the run directory.

    Args:
        run_dir: Run directory.
        thresholds: Overrides of DEFAULT_THRESHOLDS.

    Returns:
        The written file path.
    """
    output_path = run_dir / "aggregate.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as f:
        json.dump(build_aggregate(run_dir, thresholds), f, indent=2)
    return output_path
