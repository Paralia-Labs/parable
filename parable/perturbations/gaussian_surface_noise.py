"""Gaussian per-vertex noise perturbation."""

from __future__ import annotations

import numpy as np
from paralia_sdk.geometry import Mesh

from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_gaussian_surface_noise_perturbation(
    mesh: Mesh,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[Mesh, GroundTruth, dict]:
    """Adds clipped Gaussian noise to each vertex coordinate. Ground truth is unchanged.

    Args:
        mesh: Input mesh, in mm.
        ground_truth: Ground truth before this perturbation.
        rng: Random generator for this stage.
        config: All perturbation settings.

    Returns:
        The perturbed mesh, the updated ground truth, and this stage's report.
    """
    report: dict = {}

    if not config.gaussian_surface_noise.enabled:
        return mesh, ground_truth, report

    sigma_mm = float(
        rng.uniform(
            config.gaussian_surface_noise.min_sigma_mm,
            config.gaussian_surface_noise.max_sigma_mm,
        )
    )
    clip_mm = config.gaussian_surface_noise.clip_mm

    noise = rng.normal(loc=0.0, scale=sigma_mm, size=mesh.vertices.shape)

    if clip_mm is not None:
        noise = np.clip(noise, -float(clip_mm), float(clip_mm))

    noisy_vertices = mesh.vertices + noise
    noise_magnitude = np.linalg.norm(noise, axis=1)

    report.update(
        {
            "sigma_mm": sigma_mm,
            "clip_mm": None if clip_mm is None else float(clip_mm),
            "mean_noise_magnitude_mm": float(np.mean(noise_magnitude)),
            "max_noise_magnitude_mm": float(np.max(noise_magnitude)),
        }
    )

    new_mesh = Mesh(vertices=noisy_vertices, faces=mesh.faces)

    return new_mesh, ground_truth, report
