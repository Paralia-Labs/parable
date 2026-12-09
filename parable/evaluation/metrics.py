"""Per-case scoring: pose recovery and assembly of the evaluation result."""

from __future__ import annotations

import math
from collections.abc import Sequence

from parable.math_utils import axis_angle_error_degrees
from parable.types import EvaluationResult, GroundTruth, ParadigmResult


def distance_mm(first_point: Sequence[float], second_point: Sequence[float]) -> float:
    """Returns the Euclidean distance between two points."""
    return math.sqrt(
        sum(
            (float(first) - float(second)) ** 2
            for first, second in zip(first_point, second_point, strict=True)
        )
    )


def evaluate_pose_recovery(ground_truth: GroundTruth, result: ParadigmResult) -> dict:
    """Scores the recovered origin and axis against the perturbed ground truth.

    Args:
        ground_truth: Known origin and axis after perturbation.
        result: Paradigm result.

    Returns:
        Success fields plus `origin_error_mm` and `axis_error_degrees`, each
        None when paradigm returned no value.
    """
    return {
        "success": result.success,
        "runtime_seconds": result.runtime_seconds,
        "failure_stage": result.failure_stage,
        "failure_reason": result.failure_reason,
        "origin_error_mm": (
            distance_mm(result.recovered_origin, ground_truth.origin_after)
            if result.recovered_origin is not None
            else None
        ),
        "axis_error_degrees": (
            axis_angle_error_degrees(result.recovered_axis, ground_truth.axis_after)
            if result.recovered_axis is not None
            else None
        ),
    }


def evaluate_case(
    ground_truth: GroundTruth,
    result: ParadigmResult,
    sdf_backend: str,
    field_metrics: dict | None = None,
    dr_diff_grid_path: str | None = None,
    dr_baseline_heatmap_json_path: str | None = None,
    repeat_check: dict | None = None,
) -> EvaluationResult:
    """Combines pose, field, and determinism scores into one result. Performs no I/O.

    Args:
        ground_truth: Known origin and axis after perturbation.
        result: Paradigm result.
        sdf_backend: Backend used.
        field_metrics: Output of `compute_field_metrics`, when a baseline exists.
        dr_diff_grid_path: Saved difference grid path.
        dr_baseline_heatmap_json_path: Baseline heatmap path.
        repeat_check: Output of `check_repeat_determinism`, on sampled cases.

    Returns:
        The case scores.
    """
    pose = evaluate_pose_recovery(ground_truth, result)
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
