from __future__ import annotations

from pathlib import Path

import numpy as np

from parable.evaluation.field_metrics import load_dr_grid
from parable.runners.paradigm_adapter import run_paradigm


def check_repeat_determinism(mesh_path: Path, case_id: str, sdf_backend: str,
                             first_heatmap_json_path: Path, output_dir: Path) -> dict:
    """Runs paradigm exactly one more time on the identical mesh/params
    already used for this case's main invocation, and diffs the resulting
    dr grid against that first run's own heatmap.json -- reusing the
    already-computed first result as leg 1 rather than running a fresh pair,
    since a full sweep can only afford to sample this sparingly.

    Returns {repeat_max_abs_diff_mm, repeat_bitwise_identical}. If either
    run's heatmap.json isn't available (e.g. the repeat invocation failed),
    both values come back None -- a determinism check that can't complete
    should not silently report a false "identical".
    """
    repeat_case_id = f"{case_id}_repeat"
    result = run_paradigm(
        mesh_path=mesh_path, case_id=repeat_case_id, mode="api",
        save_intermediates=True, output_dir=output_dir, sdf_backend=sdf_backend,
    )

    repeat_heatmap_path = output_dir / f"{repeat_case_id}_heatmap.json"
    if not result.success or not repeat_heatmap_path.exists() or not first_heatmap_json_path.exists():
        return {"repeat_max_abs_diff_mm": None, "repeat_bitwise_identical": None}

    first_grid, _, _ = load_dr_grid(first_heatmap_json_path)
    repeat_grid, _, _ = load_dr_grid(repeat_heatmap_path)

    if first_grid.shape != repeat_grid.shape:
        return {"repeat_max_abs_diff_mm": None, "repeat_bitwise_identical": None}

    return {
        "repeat_max_abs_diff_mm": float(np.abs(repeat_grid - first_grid).max()),
        "repeat_bitwise_identical": bool(np.array_equal(first_grid, repeat_grid)),
    }
