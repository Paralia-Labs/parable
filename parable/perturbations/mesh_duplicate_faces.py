from __future__ import annotations

import numpy as np

from paradigm.api import Mesh
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def _build_face_adjacency(faces: np.ndarray):
    """Returns (adjacency, edge_to_faces). edge_to_faces maps a sorted vertex-index
    pair to the face indices sharing it (len 1 = existing boundary, len 2 = interior).

    Copied verbatim from mesh_hole.py -- no shared mesh-topology module exists yet,
    and every perturbation file is currently self-contained by convention."""
    n_faces = faces.shape[0]
    edges = np.empty((n_faces * 3, 2), dtype=np.int64)
    edges[0::3] = faces[:, [0, 1]]
    edges[1::3] = faces[:, [1, 2]]
    edges[2::3] = faces[:, [2, 0]]
    edges.sort(axis=1)  # (a,b) and (b,a) become identical
    face_ids = np.repeat(np.arange(n_faces), 3)

    order = np.lexsort((edges[:, 1], edges[:, 0]))
    sorted_edges = edges[order]
    sorted_face_ids = face_ids[order]
    boundaries = np.flatnonzero(np.any(np.diff(sorted_edges, axis=0) != 0, axis=1)) + 1
    groups_edges = np.split(sorted_edges, boundaries)
    groups_face_ids = np.split(sorted_face_ids, boundaries)

    adjacency: list[list[int]] = [[] for _ in range(n_faces)]
    edge_to_faces: dict[tuple[int, int], list[int]] = {}
    for edge_row, fids in zip(groups_edges, groups_face_ids):
        key = (int(edge_row[0, 0]), int(edge_row[0, 1]))
        fids_list = fids.tolist()
        edge_to_faces[key] = fids_list
        if len(fids_list) == 2:
            f0, f1 = fids_list
            adjacency[f0].append(f1)
            adjacency[f1].append(f0)
    return adjacency, edge_to_faces


def _grow_patch(seed, adjacency, faces, vertices, target_length, already_claimed, rng):
    """Randomized flood-fill: absorbs one random frontier face at a time, so the
    resulting patch is irregular/organic rather than a uniform disk. Stops once the
    patch's own bounding-box diagonal reaches target_length -- a target_length at or
    below the seed face's own extent naturally yields a single-face patch, so "one
    face, or a randomly sized/shaped patch" falls out with no special-casing.

    Copied verbatim from mesh_hole.py's _grow_hole (renamed only)."""
    region = {seed}
    seed_verts = faces[seed]
    bbox_min = vertices[seed_verts].min(axis=0)
    bbox_max = vertices[seed_verts].max(axis=0)

    frontier_list = [nb for nb in adjacency[seed] if nb not in already_claimed]
    frontier_set = set(frontier_list)

    while frontier_list and np.linalg.norm(bbox_max - bbox_min) < target_length:
        idx = int(rng.integers(0, len(frontier_list)))
        next_face = frontier_list[idx]
        frontier_list[idx] = frontier_list[-1]
        frontier_list.pop()
        frontier_set.discard(next_face)

        if next_face in region or next_face in already_claimed:
            continue
        region.add(next_face)
        new_verts = faces[next_face]
        bbox_min = np.minimum(bbox_min, vertices[new_verts].min(axis=0))
        bbox_max = np.maximum(bbox_max, vertices[new_verts].max(axis=0))
        for nb in adjacency[next_face]:
            if nb not in region and nb not in already_claimed and nb not in frontier_set:
                frontier_list.append(nb)
                frontier_set.add(nb)

    return region, float(np.linalg.norm(bbox_max - bbox_min))


def apply_mesh_duplicate_faces_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    report: dict = {}

    if not config.mesh_duplicate_faces.enabled:
        return mesh, ground_truth, report

    num_patches = int(rng.integers(config.mesh_duplicate_faces.min_count, config.mesh_duplicate_faces.max_count + 1))

    if num_patches == 0:
        report.update({
            "num_duplicates": 0,
            "duplicates": [],
            "duplicate_boundary_edge_count": 0,
            "duplicate_boundary_edges": [],
            "faces_added": 0,
        })
        return mesh, ground_truth, report

    n_faces = mesh.face_count
    adjacency, edge_to_faces = _build_face_adjacency(mesh.faces)

    duplicated: set[int] = set()
    duplicates_report = []
    for _ in range(num_patches):
        if len(duplicated) >= n_faces:
            break
        # Rejection sampling: uniformly random face not yet claimed by another
        # patch in this call, without ever materializing a full candidate list.
        seed = int(rng.integers(0, n_faces))
        while seed in duplicated:
            seed = int(rng.integers(0, n_faces))
        target_length = float(rng.uniform(0, config.mesh_duplicate_faces.max_length_mm))
        region, actual_length = _grow_patch(seed, adjacency, mesh.faces, mesh.vertices, target_length, duplicated, rng)
        duplicated |= region
        duplicates_report.append({
            "target_length_mm": target_length,
            "actual_length_mm": actual_length,
            "face_count": len(region),
        })

    # Perimeter of the duplicated patch(es), for the viewer's orange outline --
    # literally the same boundary computation as mesh_hole.py's boundary_edges,
    # keyed on `duplicated` instead of `removed`. Unlike mesh_hole, this isn't a
    # true open-boundary edge in the *output* mesh (nothing was removed, the
    # surface stays closed) -- it's purely a highlight silhouette around where
    # the duplicate patch sits.
    duplicate_boundary_edges = []
    for (v0, v1), face_pair in edge_to_faces.items():
        if len(face_pair) == 2:
            f0, f1 = face_pair
            if (f0 in duplicated) != (f1 in duplicated):
                duplicate_boundary_edges.append([mesh.vertices[v0].tolist(), mesh.vertices[v1].tolist()])

    # Duplicate the selected faces' vertices, exactly coincident with the
    # originals (no offset) -- each duplicated face gets its own private 3
    # vertices (no welding within the patch), which is harmless since STL is a
    # triangle-soup format anyway.
    dup_indices = np.array(list(duplicated), dtype=np.int64)
    dup_faces_orig = mesh.faces[dup_indices]
    dup_vertex_idx = dup_faces_orig.reshape(-1)
    dup_vertex_coords = mesh.vertices[dup_vertex_idx]
    base = mesh.vertices.shape[0]
    new_faces = (base + np.arange(dup_vertex_idx.shape[0])).reshape(-1, 3)

    report.update({
        "num_duplicates": num_patches,
        "duplicates": duplicates_report,
        "duplicate_boundary_edge_count": len(duplicate_boundary_edges),
        "duplicate_boundary_edges": duplicate_boundary_edges,
        "faces_added": int(new_faces.shape[0]),
    })

    # Topology mutation, not a rigid/affine transform -- ground truth left
    # untouched, same pattern as mesh_hole.py / mesh_decimation.py. Note: if
    # gaussian_surface_noise runs after this stage (it does, in cli.py's chain),
    # noise is sampled independently per vertex row, so a duplicated patch will
    # drift apart from its original by up to the sampled noise sigma -- the same
    # pre-existing tolerance mesh_hole's own boundary_edges already has, since
    # both are captured pre-noise.
    new_mesh = Mesh(
        vertices=np.vstack([mesh.vertices, dup_vertex_coords]),
        faces=np.vstack([mesh.faces, new_faces]).astype(np.int32),
    )

    return new_mesh, ground_truth, report
