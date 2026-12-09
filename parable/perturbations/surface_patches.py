"""Random surface patch selection shared by the discontinuity and duplicate perturbations."""

from __future__ import annotations

import numpy as np
from paralia_sdk.geometry import Mesh


def build_face_adjacency(
    faces: np.ndarray,
) -> tuple[list[list[int]], dict[tuple[int, int], list[int]]]:
    """Finds edge-sharing neighbors of each triangle.

    Args:
        faces: Triangle indices, shape (F, 3).

    Returns:
        Neighbor faces per face, and the faces sharing each sorted vertex pair
        (one face for an open boundary edge, two for an interior edge).
    """
    face_count = faces.shape[0]
    edges = np.empty((face_count * 3, 2), dtype=np.int64)
    edges[0::3] = faces[:, [0, 1]]
    edges[1::3] = faces[:, [1, 2]]
    edges[2::3] = faces[:, [2, 0]]
    edges.sort(axis=1)
    face_ids = np.repeat(np.arange(face_count), 3)

    order = np.lexsort((edges[:, 1], edges[:, 0]))
    sorted_edges = edges[order]
    sorted_face_ids = face_ids[order]
    group_starts = np.flatnonzero(np.any(np.diff(sorted_edges, axis=0) != 0, axis=1)) + 1

    adjacency: list[list[int]] = [[] for _ in range(face_count)]
    faces_by_edge: dict[tuple[int, int], list[int]] = {}
    for edge_group, face_group in zip(
        np.split(sorted_edges, group_starts), np.split(sorted_face_ids, group_starts), strict=True
    ):
        edge_faces = face_group.tolist()
        faces_by_edge[(int(edge_group[0, 0]), int(edge_group[0, 1]))] = edge_faces
        if len(edge_faces) == 2:
            first_face, second_face = edge_faces
            adjacency[first_face].append(second_face)
            adjacency[second_face].append(first_face)
    return adjacency, faces_by_edge


def _triangle_area(corners: np.ndarray) -> float:
    """Returns the area of a triangle given its corners, shape (3, 3)."""
    return 0.5 * float(np.linalg.norm(np.cross(corners[1] - corners[0], corners[2] - corners[0])))


def _grow_patch(
    seed_face: int,
    adjacency: list[list[int]],
    mesh: Mesh,
    target_length_mm: float,
    claimed_faces: set[int],
    rng: np.random.Generator,
) -> tuple[set[int], float, float]:
    """Grows a patch from a seed face by adding one random frontier face at a time.

    Growth stops when the patch area reaches the area of a disk of diameter
    `target_length_mm`. Area is used because a single elongated face can have
    a bounding-box diagonal longer than the target.

    Args:
        seed_face: Starting face.
        adjacency: Neighbor faces per face.
        mesh: Source mesh.
        target_length_mm: Diameter of the equivalent disk.
        claimed_faces: Faces already in other patches.
        rng: Random generator.

    Returns:
        Patch faces, bounding-box diagonal, and area in mm^2.
    """
    patch = {seed_face}
    seed_corners = mesh.vertices[mesh.faces[seed_face]]
    bounding_min = seed_corners.min(axis=0)
    bounding_max = seed_corners.max(axis=0)
    patch_area = _triangle_area(seed_corners)
    target_area = np.pi * (target_length_mm / 2) ** 2

    frontier = [face for face in adjacency[seed_face] if face not in claimed_faces]
    frontier_members = set(frontier)
    while frontier and patch_area < target_area:
        frontier_index = int(rng.integers(0, len(frontier)))
        next_face = frontier[frontier_index]
        frontier[frontier_index] = frontier[-1]
        frontier.pop()
        frontier_members.discard(next_face)

        if next_face in patch or next_face in claimed_faces:
            continue
        patch.add(next_face)
        corners = mesh.vertices[mesh.faces[next_face]]
        bounding_min = np.minimum(bounding_min, corners.min(axis=0))
        bounding_max = np.maximum(bounding_max, corners.max(axis=0))
        patch_area += _triangle_area(corners)
        for neighbor in adjacency[next_face]:
            if (
                neighbor not in patch
                and neighbor not in claimed_faces
                and neighbor not in frontier_members
            ):
                frontier.append(neighbor)
                frontier_members.add(neighbor)

    return patch, float(np.linalg.norm(bounding_max - bounding_min)), patch_area


def select_patches(
    mesh: Mesh,
    adjacency: list[list[int]],
    patch_count: int,
    max_length_mm: float,
    rng: np.random.Generator,
) -> tuple[set[int], list[dict]]:
    """Selects disjoint random patches with target diameters drawn from [0, max_length_mm].

    Args:
        mesh: Source mesh.
        adjacency: Neighbor faces per face.
        patch_count: Number of patches.
        max_length_mm: Largest target diameter.
        rng: Random generator.

    Returns:
        All selected faces, and one report dict per patch.
    """
    face_count = mesh.face_count
    claimed_faces: set[int] = set()
    reports = []
    for _ in range(patch_count):
        if len(claimed_faces) >= face_count:
            break
        seed_face = int(rng.integers(0, face_count))
        while seed_face in claimed_faces:
            seed_face = int(rng.integers(0, face_count))
        target_length_mm = float(rng.uniform(0, max_length_mm))
        patch, actual_length_mm, actual_area_mm2 = _grow_patch(
            seed_face, adjacency, mesh, target_length_mm, claimed_faces, rng
        )
        claimed_faces |= patch
        reports.append(
            {
                "target_length_mm": target_length_mm,
                "actual_length_mm": actual_length_mm,
                "face_count": len(patch),
                "actual_area_mm2": actual_area_mm2,
            }
        )
    return claimed_faces, reports


def patch_boundary_edges(
    mesh: Mesh, faces_by_edge: dict[tuple[int, int], list[int]], patch_faces: set[int]
) -> list[list[list[float]]]:
    """Lists interior edges with exactly one adjacent face in the patch set.

    Args:
        mesh: Source mesh.
        faces_by_edge: Faces sharing each sorted vertex pair.
        patch_faces: Faces in patches.

    Returns:
        Edge endpoint coordinates, each [[x, y, z], [x, y, z]].
    """
    boundary_edges = []
    for (start_vertex, end_vertex), edge_faces in faces_by_edge.items():
        if len(edge_faces) == 2:
            first_face, second_face = edge_faces
            if (first_face in patch_faces) != (second_face in patch_faces):
                boundary_edges.append(
                    [mesh.vertices[start_vertex].tolist(), mesh.vertices[end_vertex].tolist()]
                )
    return boundary_edges
