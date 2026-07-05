from __future__ import annotations

from pathlib import Path
import numpy as np

from paradigm.api import Mesh, read_mesh, write_stl
from parable.config import PerturbationConfig
from parable.math_utils import random_unit_vector, rotation_matrix
from parable.types import GroundTruth


def apply_pose_perturbation(
    clean_mesh: Path,
    perturbed_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    mesh = read_mesh(str(clean_mesh))
    report: dict = {}

    R = np.eye(3)
    t = np.zeros(3)

    if config.rotation.enabled:
        axis = random_unit_vector(rng)
        degrees = float(rng.uniform(config.rotation.min_degrees, config.rotation.max_degrees))
        R = rotation_matrix(axis, degrees)
        report["rotation_axis"] = axis.tolist()
        report["rotation_degrees"] = degrees

    if config.translation.enabled:
        direction = random_unit_vector(rng)
        magnitude = float(rng.uniform(config.translation.min_abs_mm, config.translation.max_abs_mm))
        t = direction * magnitude
        report["translation_mm"] = t.tolist()

    # Rodrigues rotation matrices are always proper rotations (det = +1, never
    # a reflection), so face winding never needs fixing here.
    transformed = (mesh.vertices @ R.T) + t
    perturbed_mesh.parent.mkdir(parents=True, exist_ok=True)
    write_stl(Mesh(vertices=transformed, faces=mesh.faces), str(perturbed_mesh))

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
        shape_pca_coefficients=ground_truth.shape_pca_coefficients,
    )
    return updated, report
