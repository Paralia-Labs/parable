from __future__ import annotations

import math
from parable.math_utils import axis_angle_error_degrees
from parable.types import GroundTruth, ParadigmResult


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
