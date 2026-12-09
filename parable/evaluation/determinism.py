"""Repeat-run determinism check of paradigm on one case."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from parable.evaluation.field_metrics import load_dr_grid
from parable.runners.paradigm_adapter import run_paradigm


def check_repeat_determinism(
    mesh_path: Path,
    case_id: str,
    sdf_backend: str,
    first_heatmap_json_path: Path,
    output_dir: Path,
) -> dict:
    """Runs paradigm once more on a case's mesh and compares dR with the first run.

    Args:
        mesh_path: Mesh used for the first run.
        case_id: Case identifier; the repeat uses `<case_id>_repeat`.
        sdf_backend: Backend used for the first run.
        first_heatmap_json_path: Heatmap of the first run.
        output_dir: Directory for the repeat heatmap.

    Returns:
        `repeat_max_abs_diff_mm` and `repeat_bitwise_identical`, both None when
        either heatmap is missing or the grids differ in shape.
    """
    repeat_case_id = f"{case_id}_repeat"
    result = run_paradigm(
        mesh_path=mesh_path,
        case_id=repeat_case_id,
        mode="api",
        save_intermediates=True,
        output_dir=output_dir,
        sdf_backend=sdf_backend,
    )
    repeat_heatmap_path = output_dir / f"{repeat_case_id}_heatmap.json"
    incomplete = {"repeat_max_abs_diff_mm": None, "repeat_bitwise_identical": None}
    if (
        not result.success
        or not repeat_heatmap_path.exists()
        or not first_heatmap_json_path.exists()
    ):
        return incomplete

    first_grid, _, _ = load_dr_grid(first_heatmap_json_path)
    repeat_grid, _, _ = load_dr_grid(repeat_heatmap_path)
    if first_grid.shape != repeat_grid.shape:
        return incomplete
    return {
        "repeat_max_abs_diff_mm": float(np.abs(repeat_grid - first_grid).max()),
        "repeat_bitwise_identical": bool(np.array_equal(first_grid, repeat_grid)),
    }
