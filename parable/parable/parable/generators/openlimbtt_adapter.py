from __future__ import annotations

from pathlib import Path
import numpy as np


def generate_clean_limb_stub(mesh_path: Path, seed: int) -> None:
    """Write a crude OBJ placeholder.

    Replace this with OpenLimbTT's Generate Random Synthetic Model.py integration.
    Keep the outward contract: given a seed and path, write a clean mesh.
    """
    rng = np.random.default_rng(seed)
    height = float(rng.uniform(140.0, 260.0))
    r0 = float(rng.uniform(35.0, 65.0))
    r1 = float(rng.uniform(20.0, 45.0))
    n = 32
    z_values = np.linspace(0, height, 8)

    verts = []
    for z in z_values:
        t = z / height
        radius = (1 - t) * r0 + t * r1
        for i in range(n):
            ang = 2 * np.pi * i / n
            wobble = 1.0 + 0.05 * np.sin(3 * ang + rng.uniform(-0.2, 0.2))
            verts.append((radius * wobble * np.cos(ang), radius * wobble * np.sin(ang), z))

    faces = []
    for ring in range(len(z_values) - 1):
        for i in range(n):
            a = ring * n + i + 1
            b = ring * n + ((i + 1) % n) + 1
            c = (ring + 1) * n + ((i + 1) % n) + 1
            d = (ring + 1) * n + i + 1
            faces.append((a, b, c, d))

    mesh_path.parent.mkdir(parents=True, exist_ok=True)
    with mesh_path.open("w", encoding="utf-8") as f:
        f.write("# placeholder synthetic residual limb OBJ\n")
        for v in verts:
            f.write(f"v {v[0]:.6f} {v[1]:.6f} {v[2]:.6f}\n")
        for face in faces:
            f.write("f " + " ".join(map(str, face)) + "\n")
