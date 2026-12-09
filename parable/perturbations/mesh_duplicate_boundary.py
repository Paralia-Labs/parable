"""Duplicate surface perturbation: adds coincident copies of random face patches."""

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


def apply_mesh_duplicate_boundary_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    """Appends exact copies of random face patches, each face with its own new vertices.

    Ground truth is unchanged. Later noise moves copies apart from their originals.

    Args:
        mesh: Input mesh, in mm.
        ground_truth: Ground truth before this perturbation.
        rng: Random generator for this stage.
        config: All perturbation settings.

    Returns:
        The perturbed mesh, the ground truth, and this stage's report, including
        patch outline edges as coordinates.
    """
    report: dict = {}
    settings = config.mesh_duplicate_boundary
    if not settings.enabled:
        return mesh, ground_truth, report

    patch_count = int(rng.integers(settings.min_count, settings.max_count + 1))
    if patch_count == 0:
        report.update(
            {
                "num_duplicate_boundaries": 0,
                "duplicate_boundaries": [],
                "duplicate_boundary_edge_count": 0,
                "duplicate_boundary_edges": [],
                "faces_added": 0,
            }
        )
        return mesh, ground_truth, report

    adjacency, faces_by_edge = build_face_adjacency(mesh.faces)
    duplicated_faces, patch_reports = select_patches(
        mesh, adjacency, patch_count, settings.max_length_mm, rng
    )
    outline_edges = patch_boundary_edges(mesh, faces_by_edge, duplicated_faces)

    source_vertex_indices = mesh.faces[np.array(list(duplicated_faces), dtype=np.int64)].reshape(-1)
    copied_vertices = mesh.vertices[source_vertex_indices]
    first_new_vertex = mesh.vertices.shape[0]
    copied_faces = (first_new_vertex + np.arange(source_vertex_indices.shape[0])).reshape(-1, 3)

    report.update(
        {
            "num_duplicate_boundaries": patch_count,
            "duplicate_boundaries": patch_reports,
            "duplicate_boundary_edge_count": len(outline_edges),
            "duplicate_boundary_edges": outline_edges,
            "faces_added": int(copied_faces.shape[0]),
        }
    )
    new_mesh = Mesh(
        vertices=np.vstack([mesh.vertices, copied_vertices]),
        faces=np.vstack([mesh.faces, copied_faces]).astype(np.int32),
    )
    return new_mesh, ground_truth, report
