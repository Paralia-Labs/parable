"""Face count reduction perturbation."""

from __future__ import annotations

import fast_simplification
import numpy as np
from paralia_sdk.geometry import Mesh

from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_mesh_decimation_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    """Reduces face count with fast_simplification. Ground truth is unchanged.

    Args:
        mesh: Input mesh, in mm.
        ground_truth: Ground truth before this perturbation.
        rng: Random generator for this stage.
        config: All perturbation settings.

    Returns:
        The perturbed mesh, the updated ground truth, and this stage's report.
    """
    report: dict = {}

    if not config.mesh_decimation.enabled:
        return mesh, ground_truth, report

    reduction = float(
        rng.uniform(
            config.mesh_decimation.min_reduction,
            config.mesh_decimation.max_reduction,
        )
    )

    faces_before = mesh.face_count
    new_vertices, new_faces = fast_simplification.simplify(
        mesh.vertices,
        mesh.faces,
        target_reduction=reduction,
    )

    report.update(
        {
            "reduction": reduction,
            "faces_before": int(faces_before),
            "faces_after": int(new_faces.shape[0]),
        }
    )

    new_mesh = Mesh(vertices=new_vertices, faces=new_faces.astype(np.int32))

    return new_mesh, ground_truth, report
