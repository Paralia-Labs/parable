"""Thin call-through into the sandboxed `generators.openlimbtt` subpackage —
the only file outside that subpackage that references it. See
`generators/openlimbtt/NOTICE.md` for the CC BY-SA 4.0 attribution that
applies to that subpackage's code and vendored data, not to this file."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np

from paralia_sdk.geometry import Mesh, write_stl
from parable.generators.openlimbtt.model import reconstruct


def generate_clean_limb(mesh_path: Path, seed: int,
                        bone_mesh_path: Optional[Path] = None) -> tuple[Mesh, np.ndarray]:
    """Generate a seeded synthetic limb via the OpenLimbTT PCA model, write
    the skin surface to mesh_path (binary STL), optionally write the bone
    surface to bone_mesh_path, and return that skin Mesh (so the perturbation
    chain can continue in-memory without re-reading what was just written)
    alongside the sampled skin-scale PCA coefficients so the caller can stash
    them in GroundTruth as an answer-key field."""
    limb = reconstruct(seed)

    mesh_path.parent.mkdir(parents=True, exist_ok=True)
    write_stl(limb.skin_mesh, str(mesh_path))

    if bone_mesh_path is not None:
        bone_mesh_path.parent.mkdir(parents=True, exist_ok=True)
        write_stl(limb.bone_mesh, str(bone_mesh_path))

    return limb.skin_mesh, limb.skin_coefficients
