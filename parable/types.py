from __future__ import annotations

from dataclasses import dataclass, asdict, field
from pathlib import Path
from typing import Any

Vector3 = tuple[float, float, float]


@dataclass
class GroundTruth:
    origin_before: Vector3 = (0.0, 0.0, 0.0)
    axis_before: Vector3 = (0.0, 0.0, 1.0)
    origin_after: Vector3 = (0.0, 0.0, 0.0)
    axis_after: Vector3 = (0.0, 0.0, 1.0)
    transform_matrix_4x4: list[list[float]] | None = None
    shape_pca_coefficients: list[float] | None = None


@dataclass
class CasePaths:
    case_dir: Path
    clean_mesh: Path
    pose_mesh: Path
    scale_mesh: Path
    decimation_mesh: Path
    mesh_hole_mesh: Path
    mesh_duplicate_faces_mesh: Path
    perturbed_mesh: Path
    paradigm_result: Path
    metrics: Path
    dr_diff: Path
    case_json: Path
    bone_mesh: Path | None = None


@dataclass
class SyntheticCase:
    case_id: str
    shape_seed: int
    pose_seed: int
    scale_seed: int
    noise_seed: int
    decimation_seed: int
    mesh_hole_seed: int
    mesh_duplicate_faces_seed: int
    paths: CasePaths
    ground_truth: GroundTruth
    defect_report: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["paths"] = {k: (str(v) if v is not None else None)
                         for k, v in self.paths.__dict__.items()}
        return data


@dataclass
class ParadigmResult:
    success: bool
    recovered_origin: Vector3 | None
    recovered_axis: Vector3 | None
    failure_stage: str | None = None
    failure_reason: str | None = None
    runtime_seconds: float | None = None
    artifacts: dict[str, str] = field(default_factory=dict)
    raw_metrics: dict[str, Any] = field(default_factory=dict)
    cap_detected: bool | None = None


@dataclass
class EvaluationResult:
    """The full per-case scoring result — see parable/CLAUDE.md's "Validation
    metrics -- design" section for the rationale behind each field. Fields
    are optional-heavy by design (matching ParadigmResult's own style): most
    cases won't have a repeat-run, stub-mode cases never have field metrics,
    only sampled cases carry a determinism check.
    """

    success: bool
    failure_stage: str | None
    failure_reason: str | None
    runtime_seconds: float | None
    cap_detected: bool | None
    # pose family -- always computed when recovered_origin/axis are present.
    # Deliberately NOT populated for isotropic_scale -- paradigm has no
    # scale-recovery mechanism to score against; see the config.py/CLAUDE.md
    # callout before wiring a scale metric in here.
    origin_error_mm: float | None
    axis_error_degrees: float | None
    # field self-consistency family -- present only when a clean-baseline
    # invocation ran (mode="api" + save_intermediates) and both runs succeeded.
    dr_rms_mm: float | None = None
    dr_max_abs_mm: float | None = None
    dr_p95_abs_mm: float | None = None
    dr_accuracy_pct: float | None = None
    dr_spatial_breakdown: dict[str, float] | None = None  # {"distal":.., "shaft":.., "proximal":..}
    dr_diff_grid_path: str | None = None
    dr_baseline_heatmap_json_path: str | None = None
    # determinism family -- present only on sampled repeat-run cases.
    repeat_max_abs_diff_mm: float | None = None
    repeat_bitwise_identical: bool | None = None
    # always recorded -- makes backend/config comparisons auditable later.
    sdf_backend: str = ""

    def to_json_dict(self) -> dict[str, Any]:
        return asdict(self)
