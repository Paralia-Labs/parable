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
