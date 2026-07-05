from __future__ import annotations

from pathlib import Path
import numpy as np
import fast_simplification

from paradigm.api import Mesh, read_mesh, write_stl
from parable.config import PerturbationConfig
from parable.types import GroundTruth


def apply_mesh_decimation_perturbation(
    input_mesh: Path,
    output_mesh: Path,
    ground_truth: GroundTruth,
    rng: np.random.Generator,
    config: PerturbationConfig,
) -> tuple[GroundTruth, dict]:
    mesh = read_mesh(str(input_mesh))
    report: dict = {}

    if not config.mesh_decimation.enabled:
        output_mesh.parent.mkdir(parents=True, exist_ok=True)
        write_stl(mesh, str(output_mesh))
        return ground_truth, report

    reduction = float(rng.uniform(
        config.mesh_decimation.min_reduction,
        config.mesh_decimation.max_reduction,
    ))

    faces_before = mesh.face_count
    new_vertices, new_faces = fast_simplification.simplify(
        mesh.vertices, mesh.faces, target_reduction=reduction,
    )

    report.update({
        "reduction": reduction,
        "faces_before": int(faces_before),
        "faces_after": int(new_faces.shape[0]),
    })

    # Topology mutation, not a rigid/affine transform — ground truth
    # (origin_after/axis_after/transform_matrix_4x4) is left untouched,
    # same pattern as gaussian_surface_noise.py.
    output_mesh.parent.mkdir(parents=True, exist_ok=True)
    write_stl(Mesh(vertices=new_vertices, faces=new_faces.astype(np.int32)), str(output_mesh))

    return ground_truth, report
