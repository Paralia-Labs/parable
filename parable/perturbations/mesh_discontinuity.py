from __future__ import annotations

import numpy as np

from paralia_sdk.geometry import Mesh
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def _build_face_adjacency(faces: np.ndarray):
    """Returns (adjacency, edge_to_faces). edge_to_faces maps a sorted vertex-index
    pair to the face indices sharing it (len 1 = existing boundary, len 2 = interior).

    Finding which faces share each edge is one vectorized numpy sort instead of
    ~3*n_faces individual dict inserts; only materializing the final ragged
    adjacency/edge_to_faces structures still needs a Python loop, since they're
    inherently variable-length per face/edge."""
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


def _face_area(tri_verts: np.ndarray) -> float:
    """Area of a single triangle given its 3 (x,y,z) vertices."""
    return 0.5 * float(np.linalg.norm(np.cross(tri_verts[1] - tri_verts[0], tri_verts[2] - tri_verts[0])))


def _grow_discontinuity(seed, adjacency, faces, vertices, target_length, already_removed, rng):
    """Randomized flood-fill: absorbs one random frontier face at a time (not a
    whole adjacency ring at once), so the resulting region is irregular/organic
    rather than a uniform disk. Stops once the region's cumulative surface area
    reaches the area of a disk of diameter target_length -- not once the
    region's bounding-box diagonal reaches target_length. Diagonal alone isn't
    a safe stopping test: a single randomly-chosen face can be elongated
    enough that its own bbox diagonal already satisfies a 20-30mm target,
    leaving a 1-face region that reports a large "length" while covering only
    ~30mm^2 of real surface (a real 24mm-diameter disk needs ~460mm^2, i.e.
    ~15 faces at this mesh's median face size) -- exactly what let
    max_length_mm=30 keep producing single-face, imperceptible defects.
    Area is the metric that actually corresponds to "how big a hole looks."

    frontier_list/frontier_set together let us pick a uniformly random frontier
    face and remove it in O(1) (swap-with-last-and-pop), instead of rebuilding
    `list(frontier)` from a set on every single growth step."""
    region = {seed}
    seed_verts = faces[seed]
    bbox_min = vertices[seed_verts].min(axis=0)
    bbox_max = vertices[seed_verts].max(axis=0)
    region_area = _face_area(vertices[seed_verts])
    target_area = np.pi * (target_length / 2) ** 2

    frontier_list = [nb for nb in adjacency[seed] if nb not in already_removed]
    frontier_set = set(frontier_list)

    while frontier_list and region_area < target_area:
        idx = int(rng.integers(0, len(frontier_list)))
        next_face = frontier_list[idx]
        frontier_list[idx] = frontier_list[-1]
        frontier_list.pop()
        frontier_set.discard(next_face)

        if next_face in region or next_face in already_removed:
            continue
        region.add(next_face)
        new_verts = faces[next_face]
        bbox_min = np.minimum(bbox_min, vertices[new_verts].min(axis=0))
        bbox_max = np.maximum(bbox_max, vertices[new_verts].max(axis=0))
        region_area += _face_area(vertices[new_verts])
        for nb in adjacency[next_face]:
            if nb not in region and nb not in already_removed and nb not in frontier_set:
                frontier_list.append(nb)
                frontier_set.add(nb)

    return region, float(np.linalg.norm(bbox_max - bbox_min)), region_area


def apply_mesh_discontinuity_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    report: dict = {}

    if not config.mesh_discontinuity.enabled:
        return mesh, ground_truth, report

    num_discontinuities = int(rng.integers(config.mesh_discontinuity.min_count, config.mesh_discontinuity.max_count + 1))

    if num_discontinuities == 0:
        report.update({
            "num_discontinuities": 0,
            "discontinuities": [],
            "boundary_edge_count": 0,
            "boundary_edges": [],
        })
        return mesh, ground_truth, report

    n_faces = mesh.face_count
    adjacency, edge_to_faces = _build_face_adjacency(mesh.faces)

    removed: set[int] = set()
    discontinuities_report = []
    for _ in range(num_discontinuities):
        if len(removed) >= n_faces:
            break
        # Rejection sampling: uniformly random face not yet removed, without
        # ever materializing a full [f for f in range(n_faces) if ...] list.
        seed = int(rng.integers(0, n_faces))
        while seed in removed:
            seed = int(rng.integers(0, n_faces))
        target_length = float(rng.uniform(0, config.mesh_discontinuity.max_length_mm))
        region, actual_length, actual_area = _grow_discontinuity(seed, adjacency, mesh.faces, mesh.vertices, target_length, removed, rng)
        removed |= region
        discontinuities_report.append({
            "target_length_mm": target_length,
            "actual_length_mm": actual_length,
            "face_count": len(region),
            "actual_area_mm2": actual_area,
        })

    # Boundary edges of the new discontinuities: previously shared by exactly 2
    # faces, now exactly one of those two faces has been removed. (Technically
    # these are open-boundary edges, not non-manifold edges in the strict sense.)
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
        "num_discontinuities": num_discontinuities,
        "discontinuities": discontinuities_report,
        "boundary_edge_count": len(boundary_edges),
        "boundary_edges": boundary_edges,
    })

    # Topology mutation, not a rigid/affine transform -- ground truth left
    # untouched, same pattern as mesh_decimation.py / gaussian_surface_noise.py.
    # Vertices are kept as-is (only faces are filtered) so the coordinates in
    # boundary_edges above stay valid against the written mesh.
    new_mesh = Mesh(vertices=mesh.vertices, faces=new_faces.astype(np.int32))

    return new_mesh, ground_truth, report
