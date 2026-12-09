"""Dataclasses for synthetic cases, paradigm results, and evaluation scores.

Field names are JSON keys in case.json, metrics.json, and the viewer.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

Vector3 = tuple[float, float, float]


@dataclass
class GroundTruth:
    """Known limb origin and axis before and after pose perturbation.

    Attributes:
        origin_before: Origin of the clean limb, in mm.
        axis_before: Unit axis of the clean limb.
        origin_after: Origin after perturbation, in mm.
        axis_after: Unit axis after perturbation.
        transform_matrix_4x4: Applied rigid transform, or None.
        shape_pca_coefficients: OpenLimbTT PCA coefficients of the shape.
    """

    origin_before: Vector3 = (0.0, 0.0, 0.0)
    axis_before: Vector3 = (0.0, 0.0, 1.0)
    origin_after: Vector3 = (0.0, 0.0, 0.0)
    axis_after: Vector3 = (0.0, 0.0, 1.0)
    transform_matrix_4x4: list[list[float]] | None = None
    shape_pca_coefficients: list[float] | None = None


@dataclass
class CasePaths:
    """Output file locations of one case.

    Stage mesh paths are written only when intermediates are saved.
    """

    case_dir: Path
    clean_mesh: Path
    pose_mesh: Path
    decimation_mesh: Path
    mesh_discontinuity_mesh: Path
    mesh_duplicate_boundary_mesh: Path
    perturbed_mesh: Path
    paradigm_result: Path
    metrics: Path
    dr_diff: Path
    case_json: Path
    bone_mesh: Path | None = None


@dataclass
class SyntheticCase:
    """One generated case: seeds per stage, output paths, ground truth, and defects.

    Attributes:
        case_id: Case identifier.
        shape_seed: Seed of the limb shape.
        pose_seed: Seed of the pose perturbation.
        noise_seed: Seed of the surface noise perturbation.
        decimation_seed: Seed of the decimation perturbation.
        mesh_discontinuity_seed: Seed of the discontinuity perturbation.
        mesh_duplicate_boundary_seed: Seed of the duplicate boundary perturbation.
        paths: Output file locations.
        ground_truth: Known origin and axis.
        defect_report: Report of each enabled perturbation, keyed by stage.
    """

    case_id: str
    shape_seed: int
    pose_seed: int
    noise_seed: int
    decimation_seed: int
    mesh_discontinuity_seed: int
    mesh_duplicate_boundary_seed: int
    paths: CasePaths
    ground_truth: GroundTruth
    defect_report: dict[str, Any] = field(default_factory=dict)

    def to_json_dict(self) -> dict[str, Any]:
        """Returns the case as a JSON-compatible dict with string paths."""
        data = asdict(self)
        data["paths"] = {
            name: (str(path) if path is not None else None)
            for name, path in self.paths.__dict__.items()
        }
        return data


@dataclass
class ParadigmResult:
    """Paradigm output for one case.

    Attributes:
        success: Whether the pipeline completed.
        recovered_origin: Recovered limb origin, in mm.
        recovered_axis: Recovered unit limb axis.
        failure_stage: Failing stage, when `success` is False.
        failure_reason: Error message, when `success` is False.
        runtime_seconds: Wall-clock runtime.
        artifacts: Saved file paths by name.
        raw_metrics: Metrics returned by paradigm.
        cap_detected: Whether paradigm found a distal cap.
    """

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
    """Scores of one case.

    Pose fields are set when paradigm returns an origin and axis. Field fields
    are set when a clean-baseline run succeeded. Repeat fields are set on
    sampled determinism cases.

    Attributes:
        success: Whether paradigm completed.
        failure_stage: Failing stage, when `success` is False.
        failure_reason: Error message, when `success` is False.
        runtime_seconds: Paradigm runtime.
        cap_detected: Whether paradigm found a distal cap.
        origin_error_mm: Distance between recovered and true origin.
        axis_error_degrees: Undirected angle between recovered and true axis.
        dr_rms_mm: RMS of dR difference from the clean baseline.
        dr_max_abs_mm: Largest absolute dR difference.
        dr_p95_abs_mm: 95th percentile absolute dR difference.
        dr_accuracy_pct: Percentage of grid points within dr_tolerance_mm.
        dr_spatial_breakdown: Mean absolute difference per third (distal, shaft, proximal).
        dr_diff_grid_path: Path of the saved difference grid.
        dr_baseline_heatmap_json_path: Path of the baseline heatmap.
        repeat_max_abs_diff_mm: Largest dR difference between repeated runs.
        repeat_bitwise_identical: Whether repeated runs matched exactly.
        sdf_backend: Paradigm SDF backend used.
    """

    success: bool
    failure_stage: str | None
    failure_reason: str | None
    runtime_seconds: float | None
    cap_detected: bool | None
    origin_error_mm: float | None
    axis_error_degrees: float | None
    dr_rms_mm: float | None = None
    dr_max_abs_mm: float | None = None
    dr_p95_abs_mm: float | None = None
    dr_accuracy_pct: float | None = None
    dr_spatial_breakdown: dict[str, float] | None = None
    dr_diff_grid_path: str | None = None
    dr_baseline_heatmap_json_path: str | None = None
    repeat_max_abs_diff_mm: float | None = None
    repeat_bitwise_identical: bool | None = None
    sdf_backend: str = ""

    def to_json_dict(self) -> dict[str, Any]:
        """Returns the scores as a JSON-compatible dict."""
        return asdict(self)
