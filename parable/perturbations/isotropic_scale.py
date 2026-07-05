from __future__ import annotations

from pathlib import Path
import numpy as np

from paradigm.api import Mesh, read_mesh, write_stl
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_isotropic_scale_perturbation(
    input_mesh: Path,
    output_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    mesh = read_mesh(str(input_mesh))
    report: dict = {}

    if not config.isotropic_scale.enabled:
        output_mesh.parent.mkdir(parents=True, exist_ok=True)
        write_stl(mesh, str(output_mesh))
        return ground_truth, report

    scale = float(rng.uniform(
        config.isotropic_scale.min_factor,
        config.isotropic_scale.max_factor,
    ))

    # A positive scale factor is a proper (det > 0) linear map, so face
    # winding never needs fixing here (same reasoning as pose.py's rotation).
    scaled_vertices = mesh.vertices * scale

    origin_after = np.array(ground_truth.origin_after, dtype=float) * scale
    axis_after = np.array(ground_truth.axis_after, dtype=float)
    axis_after = axis_after / np.linalg.norm(axis_after)

    T_scale = np.eye(4)
    T_scale[:3, :3] *= scale

    if ground_truth.transform_matrix_4x4 is not None:
        T_prev = np.array(ground_truth.transform_matrix_4x4, dtype=float)
        T = T_scale @ T_prev
    else:
        T = T_scale

    updated = GroundTruth(
        origin_before=ground_truth.origin_before,
        axis_before=ground_truth.axis_before,
        origin_after=tuple(float(x) for x in origin_after),
        axis_after=tuple(float(x) for x in axis_after),
        transform_matrix_4x4=T.tolist(),
        shape_pca_coefficients=ground_truth.shape_pca_coefficients,
    )

    report["scale_factor"] = scale

    output_mesh.parent.mkdir(parents=True, exist_ok=True)
    write_stl(Mesh(vertices=scaled_vertices, faces=mesh.faces), str(output_mesh))

    return updated, report
