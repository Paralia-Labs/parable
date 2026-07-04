from __future__ import annotations

from pathlib import Path
import numpy as np

from parable.config import PerturbationConfig
from parable.math_utils import random_unit_vector, rotation_matrix
from parable.types import GroundTruth


def read_obj_vertices_faces(path: Path):
    verts, other = [], []
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            if line.startswith("v "):
                _, x, y, z = line.split()[:4]
                verts.append([float(x), float(y), float(z)])
            else:
                other.append(line)
    return np.array(verts, dtype=float), other


def write_obj_with_vertices(src_path: Path, dst_path: Path, verts: np.ndarray) -> None:
    vi = 0
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with src_path.open("r", encoding="utf-8") as src, dst_path.open("w", encoding="utf-8") as dst:
        for line in src:
            if line.startswith("v "):
                x, y, z = verts[vi]
                dst.write(f"v {x:.6f} {y:.6f} {z:.6f}\n")
                vi += 1
            else:
                dst.write(line)


def apply_pose_perturbation(
    clean_mesh: Path,
    perturbed_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    verts, _ = read_obj_vertices_faces(clean_mesh)
    report: dict = {}

    R = np.eye(3)
    t = np.zeros(3)

    if config.rotation.enabled:
        axis = random_unit_vector(rng)
        degrees = float(rng.uniform(-config.rotation.max_degrees, config.rotation.max_degrees))
        R = rotation_matrix(axis, degrees)
        report["rotation_axis"] = axis.tolist()
        report["rotation_degrees"] = degrees

    if config.translation.enabled:
        t = rng.uniform(-config.translation.max_abs_mm, config.translation.max_abs_mm, size=3)
        report["translation_mm"] = t.tolist()

    transformed = (verts @ R.T) + t
    write_obj_with_vertices(clean_mesh, perturbed_mesh, transformed)

    origin_before = np.array(ground_truth.origin_before, dtype=float)
    axis_before = np.array(ground_truth.axis_before, dtype=float)
    origin_after = R @ origin_before + t
    axis_after = R @ axis_before

    T = np.eye(4)
    T[:3, :3] = R
    T[:3, 3] = t

    updated = GroundTruth(
        origin_before=ground_truth.origin_before,
        axis_before=ground_truth.axis_before,
        origin_after=tuple(float(x) for x in origin_after),
        axis_after=tuple(float(x) for x in axis_after),
        transform_matrix_4x4=T.tolist(),
    )
    return updated, report
