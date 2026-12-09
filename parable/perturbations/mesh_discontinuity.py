"""Surface hole perturbation: removes random patches of faces."""

from __future__ import annotations

import numpy as np
from paralia_sdk.geometry import Mesh

from parable.config import PerturbationConfig
from parable.perturbations.surface_patches import (
    build_face_adjacency,
    patch_boundary_edges,
    select_patches,
)
from parable.types import GroundTruth


def apply_mesh_discontinuity_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    """Removes random face patches, leaving holes. Vertices and ground truth are unchanged.

    Args:
        mesh: Input mesh, in mm.
        ground_truth: Ground truth before this perturbation.
        rng: Random generator for this stage.
        config: All perturbation settings.

    Returns:
        The perturbed mesh, the ground truth, and this stage's report, including
        hole boundary edges as coordinates.
    """
    report: dict = {}
    settings = config.mesh_discontinuity
    if not settings.enabled:
        return mesh, ground_truth, report

    discontinuity_count = int(rng.integers(settings.min_count, settings.max_count + 1))
    if discontinuity_count == 0:
        report.update(
            {
                "num_discontinuities": 0,
                "discontinuities": [],
                "boundary_edge_count": 0,
                "boundary_edges": [],
            }
        )
        return mesh, ground_truth, report

    adjacency, faces_by_edge = build_face_adjacency(mesh.faces)
    removed_faces, patch_reports = select_patches(
        mesh, adjacency, discontinuity_count, settings.max_length_mm, rng
    )
    boundary_edges = patch_boundary_edges(mesh, faces_by_edge, removed_faces)

    is_kept = np.ones(mesh.face_count, dtype=bool)
    if removed_faces:
        is_kept[list(removed_faces)] = False

    report.update(
        {
            "num_discontinuities": discontinuity_count,
            "discontinuities": patch_reports,
            "boundary_edge_count": len(boundary_edges),
            "boundary_edges": boundary_edges,
        }
    )
    new_mesh = Mesh(vertices=mesh.vertices, faces=mesh.faces[is_kept].astype(np.int32))
    return new_mesh, ground_truth, report
