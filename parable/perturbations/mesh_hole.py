from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import numpy as np

from paradigm.api import Mesh, read_mesh, write_stl
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def _build_face_adjacency(faces: np.ndarray):
    """Returns (adjacency, edge_to_faces). edge_to_faces maps a sorted vertex-index
    pair to the face indices sharing it (len 1 = existing boundary, len 2 = interior)."""
    edge_to_faces: dict[tuple[int, int], list[int]] = defaultdict(list)
    for fi, tri in enumerate(faces):
        for a, b in ((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0])):
            edge_to_faces[(a, b) if a < b else (b, a)].append(fi)
    adjacency: list[list[int]] = [[] for _ in range(len(faces))]
    for face_pair in edge_to_faces.values():
        if len(face_pair) == 2:
            f0, f1 = face_pair
            adjacency[f0].append(f1)
            adjacency[f1].append(f0)
    return adjacency, edge_to_faces


def _grow_hole(seed, adjacency, faces, vertices, target_length, already_removed, rng):
    """Randomized flood-fill: absorbs one random frontier face at a time (not a
    whole adjacency ring at once), so the resulting region is irregular/organic
    rather than a uniform disk. Stops once the region's own bounding-box
    diagonal -- its actual largest dimension -- reaches target_length."""
    region = {seed}
    seed_verts = faces[seed]
    bbox_min = vertices[seed_verts].min(axis=0)
    bbox_max = vertices[seed_verts].max(axis=0)

    frontier = {nb for nb in adjacency[seed] if nb not in already_removed}

    while frontier and np.linalg.norm(bbox_max - bbox_min) < target_length:
        next_face = int(rng.choice(list(frontier)))
        frontier.discard(next_face)
        if next_face in region or next_face in already_removed:
            continue
        region.add(next_face)
        new_verts = faces[next_face]
        bbox_min = np.minimum(bbox_min, vertices[new_verts].min(axis=0))
        bbox_max = np.maximum(bbox_max, vertices[new_verts].max(axis=0))
        frontier.update(nb for nb in adjacency[next_face] if nb not in region and nb not in already_removed)

    return region, float(np.linalg.norm(bbox_max - bbox_min))


def apply_mesh_hole_perturbation(
    input_mesh: Path,
    output_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    mesh = read_mesh(str(input_mesh))
    report: dict = {}

    if not config.mesh_hole.enabled:
        output_mesh.parent.mkdir(parents=True, exist_ok=True)
        write_stl(mesh, str(output_mesh))
        return ground_truth, report

    num_holes = int(rng.integers(config.mesh_hole.min_count, config.mesh_hole.max_count + 1))
    n_faces = mesh.face_count
    adjacency, edge_to_faces = _build_face_adjacency(mesh.faces)

    removed: set[int] = set()
    holes_report = []
    for _ in range(num_holes):
        candidates = [f for f in range(n_faces) if f not in removed]
        if not candidates:
            break
        seed = int(rng.choice(candidates))
        target_length = float(rng.uniform(0, config.mesh_hole.max_length_mm))
        region, actual_length = _grow_hole(seed, adjacency, mesh.faces, mesh.vertices, target_length, removed, rng)
        removed |= region
        holes_report.append({
            "target_length_mm": target_length,
            "actual_length_mm": actual_length,
            "face_count": len(region),
        })

    # Boundary edges of the new holes: previously shared by exactly 2 faces,
    # now exactly one of those two faces has been removed. (Technically these
    # are open-boundary edges, not non-manifold edges in the strict sense.)
    boundary_edges = []
    for (v0, v1), face_pair in edge_to_faces.items():
        if len(face_pair) == 2:
            f0, f1 = face_pair
            if (f0 in removed) != (f1 in removed):
                boundary_edges.append([mesh.vertices[v0].tolist(), mesh.vertices[v1].tolist()])

    kept_mask = np.ones(n_faces, dtype=bool)
    if removed:
        kept_mask[list(removed)] = False
    new_faces = mesh.faces[kept_mask]

    report.update({
        "num_holes": num_holes,
        "holes": holes_report,
        "boundary_edge_count": len(boundary_edges),
        "boundary_edges": boundary_edges,
    })

    # Topology mutation, not a rigid/affine transform -- ground truth left
    # untouched, same pattern as mesh_decimation.py / gaussian_surface_noise.py.
    # Vertices are kept as-is (only faces are filtered) so the coordinates in
    # boundary_edges above stay valid against the written mesh.
    output_mesh.parent.mkdir(parents=True, exist_ok=True)
    write_stl(Mesh(vertices=mesh.vertices, faces=new_faces.astype(np.int32)), str(output_mesh))

    return ground_truth, report
