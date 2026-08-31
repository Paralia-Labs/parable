"""
Synthetic residual-limb reconstruction, ported from abel-research/OpenLimbTT's
`Generate Random Synthetic Model.py` (version-2025-07).

Licensing (see NOTICE.md in this directory for the full picture):
    This file is distributed under this repository's BSD 2-Clause License.
    It is adapted from OpenLimbTT's `Generate Random Synthetic Model.py`,
    which upstream licenses under the MIT License:

        Copyright (c) OpenLimbTT contributors, University of Southampton.
        Licensed under the MIT License. See abel-research/OpenLimbTT's
        CODE-LICENSE for the full text.

    The shape-model data this file loads from `data/` is licensed separately
    under CC BY-SA 4.0 and is NOT covered by the above. No data is embedded
    in this file.

The original script samples 32 PCA coefficients (skin-only scale) from
per-mode ranges calibrated during training, runs them through a linear
regression model (`LR.pkl`) to predict full-model (skin+bone) coefficients,
then reconstructs `mean_vertices + sum(mode_i * coefficient_i)` against a
combined skin+bone mean mesh (`Mean-Limb.stl`).

Two real bugs in the original are fixed here:
  - The vertex-sum assignment isn't parenthesized/continued across lines, so
    in real Python only modes 1-2 of 32 actually applied to the mesh; modes
    3-32 were computed and silently discarded as no-op expression statements.
    This port sums across all 32 via `np.einsum`.
  - Sampling used unseeded `random.choice`; this port takes an explicit seed
    (`np.random.default_rng`), since the seed itself is a ground-truth field.

Skin/bone split: `Mean-Limb.stl`'s raw (unwelded) per-triangle vertex order is
a straight concatenation of the skin surface's triangles followed by the bone
surface's triangles — confirmed empirically: `Mean-Skin.stl`'s raw vertex
count is exactly `_SKIN_RAW_VERTEX_SPLIT`, and its bounding box matches
`Mean-Limb.stl`'s first block exactly. This is what makes the split below
valid without a second reconstruction pass or a separate skin-only model
(none is shipped in version-2025-07 — "skin-only" enters only via the
per-mode sampling ranges below, calibrated against a skin-only model during
OpenLimbTT's own training).
"""

from __future__ import annotations

import pickle
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np

from paralia_sdk.geometry import Mesh, read_stl_raw, weld_triangle_soup, align_mesh_to_world_z

_DATA_DIR = Path(__file__).parent / "data"
_MEAN_STL = _DATA_DIR / "Mean-Limb.stl"
_COMPONENTS_NPY = _DATA_DIR / "Components16.npy"
_LR_PKL = _DATA_DIR / "LR.pkl"

# Verbatim per-mode (min, max) sampling ranges from the original script (its
# `component[0]` .. `component[31]` assignments) — calibrated against a
# skin-only PCA model fit during OpenLimbTT's training. These feed the LR
# model below, they are not used directly as reconstruction coefficients.
SAMPLE_RANGES: tuple = (
    (-17.04, 24.25), (-10.38, 16.42), (-8.41, 10.04), (-6.42, 11.66),
    (-4.73, 5.21), (-4 / 3, 4.38), (-4.01, 4.01), (-2.55, 2.68),
    (-2.26, 2.5), (-1.97, 2.49), (-1.54, 2.2), (-0.96, 2.48),
    (-1.46, 2.49), (-0.96, 1.66), (-1.12, 1.65), (-0.95, 1.14),
    (-0.9, 0.97), (-0.7, 0.83), (-0.66, 1.23), (-0.49, 0.96),
    (-0.62, 0.73), (-0.53, 0.69), (-0.61, 0.75), (-0.45, 0.54),
    (-0.37, 0.5), (-0.46, 0.5), (-0.39, 0.46), (-0.32, 0.42),
    (-0.28, 0.35), (-0.32, 0.32), (-0.22, 0.26), (-0.22, 0.37),
)
N_MODES = len(SAMPLE_RANGES)
assert N_MODES == 32

# mean_raw's per-triangle vertices [0:_SKIN_RAW_VERTEX_SPLIT] are the skin
# surface; the rest are the bone surface. See module docstring.
_SKIN_FACE_COUNT = 19161
_SKIN_RAW_VERTEX_SPLIT = _SKIN_FACE_COUNT * 3  # 57483

_mean_raw_cache: Optional[np.ndarray] = None
_components_cache: Optional[np.ndarray] = None
_lr_model_cache = None


def _load_mean_raw() -> np.ndarray:
    global _mean_raw_cache
    if _mean_raw_cache is None:
        _mean_raw_cache = read_stl_raw(str(_MEAN_STL))
    return _mean_raw_cache


def _load_components() -> np.ndarray:
    global _components_cache
    if _components_cache is None:
        raw = np.load(_COMPONENTS_NPY).astype(np.float64)
        n_raw_verts = _load_mean_raw().shape[0]
        _components_cache = raw.reshape(raw.shape[0], n_raw_verts, 3)
    return _components_cache


def _load_lr_model():
    global _lr_model_cache
    if _lr_model_cache is None:
        with open(_LR_PKL, "rb") as fh:
            _lr_model_cache = pickle.load(fh)
    return _lr_model_cache


def sample_coefficients(rng: np.random.Generator) -> np.ndarray:
    """One skin-scaled coefficient per mode, from the real per-mode ranges —
    matches the original script's `random.choice(np.linspace(lo, hi, 100))`
    per mode, but reproducibly seeded rather than using module-global
    `random.choice`."""
    return np.array([rng.choice(np.linspace(lo, hi, 100)) for lo, hi in SAMPLE_RANGES])


@dataclass
class ReconstructedLimb:
    skin_mesh: Mesh
    bone_mesh: Mesh
    skin_coefficients: np.ndarray        # (32,) raw sampled, skin-scaled — ground truth
    full_model_coefficients: np.ndarray  # (32,) LR-predicted, used for reconstruction


def reconstruct(seed: int) -> ReconstructedLimb:
    rng = np.random.default_rng(seed)
    mean_raw = _load_mean_raw()
    modes = _load_components()
    lr = _load_lr_model()

    skin_coeffs = sample_coefficients(rng)
    full_coeffs = lr.predict(skin_coeffs.reshape(1, N_MODES))[0, :]

    # Bug fix vs. the original: sum across ALL 32 modes (einsum over the mode
    # axis), not just the first two.
    recon = mean_raw + np.einsum("kij,k->ij", modes, full_coeffs)

    # Mean-Limb.stl / Components16.npy are meter-scale, but everything downstream
    # (parable's perturbation magnitudes, paradigm's core/sdf.py voxel_size/pad/
    # epsilon constants, evaluation's origin_error_mm) assumes millimeters.
    # Convert once here rather than patching every mm-labeled consumer.
    recon = recon * 1000.0

    skin_mesh = weld_triangle_soup(recon[:_SKIN_RAW_VERTEX_SPLIT])
    bone_mesh = weld_triangle_soup(recon[_SKIN_RAW_VERTEX_SPLIT:])

    # Adapt OpenLimbTT's output to paradigm's conventions, not the reverse:
    # align the skin mesh (what parable actually builds cases from — a real
    # scanner never sees bone) to world Z via paradigm's own real alignment
    # algorithm, so parable's ground truth (origin_before=(0,0,0),
    # axis_before=(0,0,1)) is correct by construction. bone_mesh is left in
    # OpenLimbTT's original reconstruction frame — it isn't consumed by
    # paradigm today, so keeping it spatially registered with the aligned
    # skin_mesh isn't worth the extra transform bookkeeping yet.
    skin_mesh = align_mesh_to_world_z(skin_mesh).mesh

    return ReconstructedLimb(
        skin_mesh=skin_mesh,
        bone_mesh=bone_mesh,
        skin_coefficients=skin_coeffs,
        full_model_coefficients=full_coeffs,
    )
