"""Entry point to the CC BY-SA 4.0 `generators.openlimbtt` subpackage."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from paralia_sdk.geometry import Mesh, write_stl

from parable.generators.openlimbtt.model import reconstruct


def generate_clean_limb(
    mesh_path: Path, seed: int, bone_mesh_path: Path | None = None
) -> tuple[Mesh, np.ndarray]:
    """Generates a seeded synthetic limb and writes it as binary STL.

    Args:
        mesh_path: Destination of the skin surface.
        seed: Shape seed.
        bone_mesh_path: Destination of the bone surface, or None to skip it.

    Returns:
        The skin mesh and its PCA coefficients.
    """
    limb = reconstruct(seed)

    mesh_path.parent.mkdir(parents=True, exist_ok=True)
    write_stl(limb.skin_mesh, str(mesh_path))

    if bone_mesh_path is not None:
        bone_mesh_path.parent.mkdir(parents=True, exist_ok=True)
        write_stl(limb.bone_mesh, str(bone_mesh_path))

    return limb.skin_mesh, limb.skin_coefficients
