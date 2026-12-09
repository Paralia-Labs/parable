"""Rigid pose perturbation: random rotation and translation."""

from __future__ import annotations

import numpy as np
from paralia_sdk.geometry import Mesh

from parable.config import PerturbationConfig
from parable.math_utils import random_unit_vector, rotation_matrix
from parable.types import GroundTruth


def apply_pose_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    """Rotates and translates a mesh and updates the ground truth to match.

    Args:
        mesh: Input mesh, in mm.
        ground_truth: Ground truth before this perturbation.
        rng: Random generator for this stage.
        config: All perturbation settings.

    Returns:
        The perturbed mesh, the updated ground truth, and this stage's report.
    """
    report: dict = {}

    rotation = np.eye(3)
    translation = np.zeros(3)

    if config.rotation.enabled:
        axis = random_unit_vector(rng)
        degrees = float(rng.uniform(config.rotation.min_degrees, config.rotation.max_degrees))
        rotation = rotation_matrix(axis, degrees)
        report["rotation_axis"] = axis.tolist()
        report["rotation_degrees"] = degrees

    if config.translation.enabled:
        direction = random_unit_vector(rng)
        magnitude = float(rng.uniform(config.translation.min_abs_mm, config.translation.max_abs_mm))
        translation = direction * magnitude
        report["translation_mm"] = translation.tolist()

    new_mesh = Mesh(vertices=(mesh.vertices @ rotation.T) + translation, faces=mesh.faces)

    origin_before = np.array(ground_truth.origin_before, dtype=float)
    axis_before = np.array(ground_truth.axis_before, dtype=float)
    origin_after = rotation @ origin_before + translation
    axis_after = rotation @ axis_before

    transform = np.eye(4)
    transform[:3, :3] = rotation
    transform[:3, 3] = translation

    updated = GroundTruth(
        origin_before=ground_truth.origin_before,
        axis_before=ground_truth.axis_before,
        origin_after=tuple(float(value) for value in origin_after),
        axis_after=tuple(float(value) for value in axis_after),
        transform_matrix_4x4=transform.tolist(),
        shape_pca_coefficients=ground_truth.shape_pca_coefficients,
    )
    return new_mesh, updated, report
