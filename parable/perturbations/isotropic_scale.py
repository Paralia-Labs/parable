from __future__ import annotations

import numpy as np

from paradigm.api import Mesh
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_isotropic_scale_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    report: dict = {}

    if not config.isotropic_scale.enabled:
        return mesh, ground_truth, report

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

    new_mesh = Mesh(vertices=scaled_vertices, faces=mesh.faces)

    return new_mesh, updated, report
