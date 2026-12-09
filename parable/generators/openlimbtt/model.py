"""Synthetic residual-limb reconstruction from the OpenLimbTT shape model.

Adapted from abel-research/OpenLimbTT `Generate Random Synthetic Model.py`
(version-2025-07), MIT License, Copyright (c) OpenLimbTT contributors,
University of Southampton. This file is BSD 2-Clause. The `data/` files are
CC BY-SA 4.0; see NOTICE.md.

Differences from upstream: all 32 modes are summed (upstream applies only
modes 1-2), and sampling is seeded.
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from paralia_sdk.geometry import Mesh, align_mesh_to_world_z, read_stl_raw, weld_triangle_soup

_DATA_DIR = Path(__file__).parent / "data"
_MEAN_STL = _DATA_DIR / "Mean-Limb.stl"
_COMPONENTS_NPY = _DATA_DIR / "Components16.npy"
_LR_PKL = _DATA_DIR / "LR.pkl"

# Upstream per-mode (min, max) ranges of skin-scale coefficients; inputs to LR.pkl.
SAMPLE_RANGES: tuple = (
    (-17.04, 24.25),
    (-10.38, 16.42),
    (-8.41, 10.04),
    (-6.42, 11.66),
    (-4.73, 5.21),
    (-4 / 3, 4.38),
    (-4.01, 4.01),
    (-2.55, 2.68),
    (-2.26, 2.5),
    (-1.97, 2.49),
    (-1.54, 2.2),
    (-0.96, 2.48),
    (-1.46, 2.49),
    (-0.96, 1.66),
    (-1.12, 1.65),
    (-0.95, 1.14),
    (-0.9, 0.97),
    (-0.7, 0.83),
    (-0.66, 1.23),
    (-0.49, 0.96),
    (-0.62, 0.73),
    (-0.53, 0.69),
    (-0.61, 0.75),
    (-0.45, 0.54),
    (-0.37, 0.5),
    (-0.46, 0.5),
    (-0.39, 0.46),
    (-0.32, 0.42),
    (-0.28, 0.35),
    (-0.32, 0.32),
    (-0.22, 0.26),
    (-0.22, 0.37),
)
MODE_COUNT = len(SAMPLE_RANGES)

# Mean-Limb.stl lists the skin triangles first, then the bone triangles.
_SKIN_FACE_COUNT = 19161
_SKIN_RAW_VERTEX_SPLIT = _SKIN_FACE_COUNT * 3
_METERS_TO_MM = 1000.0
_SAMPLES_PER_RANGE = 100

_mean_raw_cache: np.ndarray | None = None
_components_cache: np.ndarray | None = None
_lr_model_cache = None


def _load_mean_raw() -> np.ndarray:
    """Returns the unwelded per-triangle vertices of the mean limb, in meters."""
    global _mean_raw_cache
    if _mean_raw_cache is None:
        _mean_raw_cache = read_stl_raw(str(_MEAN_STL))
    return _mean_raw_cache


def _load_components() -> np.ndarray:
    """Returns the PCA modes, shape (modes, raw vertices, 3), in meters."""
    global _components_cache
    if _components_cache is None:
        components = np.load(_COMPONENTS_NPY).astype(np.float64)
        _components_cache = components.reshape(components.shape[0], _load_mean_raw().shape[0], 3)
    return _components_cache


def _load_lr_model():
    """Returns the regression mapping skin-scale to full-model coefficients."""
    global _lr_model_cache
    if _lr_model_cache is None:
        with open(_LR_PKL, "rb") as f:
            _lr_model_cache = pickle.load(f)
    return _lr_model_cache


def sample_coefficients(rng: np.random.Generator) -> np.ndarray:
    """Draws one skin-scale coefficient per mode from 100 evenly spaced values in its range.

    Args:
        rng: Random generator.

    Returns:
        Coefficients, shape (32,).
    """
    return np.array(
        [
            rng.choice(np.linspace(lower, upper, _SAMPLES_PER_RANGE))
            for lower, upper in SAMPLE_RANGES
        ]
    )


@dataclass
class ReconstructedLimb:
    """One generated limb.

    Attributes:
        skin_mesh: Skin surface in mm, aligned to world Z.
        bone_mesh: Bone surface in mm, in the model frame.
        skin_coefficients: Sampled skin-scale coefficients, shape (32,).
        full_model_coefficients: Predicted full-model coefficients, shape (32,).
    """

    skin_mesh: Mesh
    bone_mesh: Mesh
    skin_coefficients: np.ndarray
    full_model_coefficients: np.ndarray


def reconstruct(seed: int) -> ReconstructedLimb:
    """Generates a limb: mean shape plus the weighted sum of all modes, in mm.

    The skin is aligned to world Z with `align_mesh_to_world_z`, so the ground
    truth origin (0, 0, 0) and axis (0, 0, 1) hold by construction.

    Args:
        seed: Shape seed.

    Returns:
        The skin and bone meshes and their coefficients.
    """
    skin_coefficients = sample_coefficients(np.random.default_rng(seed))
    full_model_coefficients = _load_lr_model().predict(skin_coefficients.reshape(1, MODE_COUNT))[
        0, :
    ]
    vertices_mm = (
        _load_mean_raw() + np.einsum("kij,k->ij", _load_components(), full_model_coefficients)
    ) * _METERS_TO_MM
    return ReconstructedLimb(
        skin_mesh=align_mesh_to_world_z(
            weld_triangle_soup(vertices_mm[:_SKIN_RAW_VERTEX_SPLIT])
        ).mesh,
        bone_mesh=weld_triangle_soup(vertices_mm[_SKIN_RAW_VERTEX_SPLIT:]),
        skin_coefficients=skin_coefficients,
        full_model_coefficients=full_model_coefficients,
    )
