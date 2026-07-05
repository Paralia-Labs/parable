from __future__ import annotations

from pathlib import Path
import numpy as np

from paradigm.api import Mesh, read_mesh, write_stl
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_gaussian_surface_noise_perturbation(
    input_mesh: Path,
    output_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    mesh = read_mesh(str(input_mesh))
    report: dict = {}

    if not config.gaussian_surface_noise.enabled:
        output_mesh.parent.mkdir(parents=True, exist_ok=True)
        write_stl(mesh, str(output_mesh))
        return ground_truth, report

    sigma_mm = float(rng.uniform(
        config.gaussian_surface_noise.min_sigma_mm,
        config.gaussian_surface_noise.max_sigma_mm,
    ))
    clip_mm = config.gaussian_surface_noise.clip_mm

    noise = rng.normal(loc=0.0, scale=sigma_mm, size=mesh.vertices.shape)

    if clip_mm is not None:
        noise = np.clip(noise, -float(clip_mm), float(clip_mm))

    noisy_vertices = mesh.vertices + noise
    noise_magnitude = np.linalg.norm(noise, axis=1)

    report.update({
        "sigma_mm": sigma_mm,
        "clip_mm": None if clip_mm is None else float(clip_mm),
        "mean_noise_magnitude_mm": float(np.mean(noise_magnitude)),
        "max_noise_magnitude_mm": float(np.max(noise_magnitude)),
    })

    # Per-vertex noise is not a rigid/affine transform, so ground truth
    # (origin_after/axis_after/transform_matrix_4x4) is left untouched.
    output_mesh.parent.mkdir(parents=True, exist_ok=True)
    write_stl(Mesh(vertices=noisy_vertices, faces=mesh.faces), str(output_mesh))

    return ground_truth, report
