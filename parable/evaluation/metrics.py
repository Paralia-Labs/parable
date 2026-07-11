from __future__ import annotations

import math
from parable.math_utils import axis_angle_error_degrees
from parable.types import EvaluationResult, GroundTruth, ParadigmResult


def distance_mm(a, b) -> float:
    return math.sqrt(sum((float(x) - float(y)) ** 2 for x, y in zip(a, b)))


def evaluate_pose_recovery(gt: GroundTruth, result: ParadigmResult) -> dict:
    metrics = {
        "success": result.success,
        "runtime_seconds": result.runtime_seconds,
        "failure_stage": result.failure_stage,
        "failure_reason": result.failure_reason,
    }

    if result.recovered_origin is not None:
        metrics["origin_error_mm"] = distance_mm(result.recovered_origin, gt.origin_after)
    else:
        metrics["origin_error_mm"] = None

    if result.recovered_axis is not None:
        metrics["axis_error_degrees"] = axis_angle_error_degrees(result.recovered_axis, gt.axis_after)
    else:
        metrics["axis_error_degrees"] = None

    return metrics


def evaluate_case(
    gt: GroundTruth,
    result: ParadigmResult,
    sdf_backend: str,
    field_metrics: dict | None = None,
    dr_diff_grid_path: str | None = None,
    dr_baseline_heatmap_json_path: str | None = None,
    repeat_check: dict | None = None,
) -> EvaluationResult:
    """Assembles the full per-case EvaluationResult: pose recovery (always),
    cap_detected (from the ParadigmResult paradigm.api already surfaces this
    on), field self-consistency (only when the caller has already computed
    field_metrics -- see field_metrics.py::compute_field_metrics, run once
    per case in cli.py when a clean-baseline invocation succeeded), and a
    determinism check (only on sampled cases -- see determinism.py).

    This function does no I/O and does not itself run paradigm again --
    cli.py owns invocation and file writes; this just combines already-
    computed pieces into one typed result.
    """
    pose = evaluate_pose_recovery(gt, result)
    field_metrics = field_metrics or {}
    repeat_check = repeat_check or {}

    return EvaluationResult(
        success=pose["success"],
        failure_stage=pose["failure_stage"],
        failure_reason=pose["failure_reason"],
        runtime_seconds=pose["runtime_seconds"],
        cap_detected=result.cap_detected,
        origin_error_mm=pose["origin_error_mm"],
        axis_error_degrees=pose["axis_error_degrees"],
        dr_rms_mm=field_metrics.get("dr_rms_mm"),
        dr_max_abs_mm=field_metrics.get("dr_max_abs_mm"),
        dr_p95_abs_mm=field_metrics.get("dr_p95_abs_mm"),
        dr_accuracy_pct=field_metrics.get("dr_accuracy_pct"),
        dr_spatial_breakdown=field_metrics.get("dr_spatial_breakdown"),
        dr_diff_grid_path=dr_diff_grid_path,
        dr_baseline_heatmap_json_path=dr_baseline_heatmap_json_path,
        repeat_max_abs_diff_mm=repeat_check.get("repeat_max_abs_diff_mm"),
        repeat_bitwise_identical=repeat_check.get("repeat_bitwise_identical"),
        sdf_backend=sdf_backend,
    )
