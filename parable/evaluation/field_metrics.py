from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def load_dr_grid(heatmap_json_path: Path) -> tuple[np.ndarray, int, int]:
    """Reads a paradigm save_intermediates heatmap.json artifact and returns
    the flat "dr" array reshaped to (U, V) row-major, plus U and V.

    paralia_sdk's ParadigmRunResult never exposes the dr array directly
    (only dr_min/dr_max in its metrics dict) -- the full field only exists
    in the optional heatmap payload, written to disk here as heatmap.json.
    This is why field self-consistency scoring requires
    save_intermediates=True on both the perturbed and clean-baseline
    invocations.
    """
    with heatmap_json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    U = int(data["U"])
    V = int(data["V"])
    dr = np.asarray(data["dr"], dtype=np.float64).reshape(U, V)
    return dr, U, V


def compute_field_metrics(baseline_grid: np.ndarray, perturbed_grid: np.ndarray,
                          tolerance_mm: float) -> tuple[dict, np.ndarray]:
    """Compares the dR field recovered from a damaged (perturbed) scan
    against the field recovered from the same specimen's clean baseline (the
    mesh after pose+scale but before any non-invertible defect -- see
    parable/CLAUDE.md's "Validation metrics -- design" for why that's the
    correct baseline, not the original pre-perturbation mesh).

    Returns (stats_dict, diff_grid) where stats_dict has:
      dr_rms_mm, dr_max_abs_mm, dr_p95_abs_mm, dr_accuracy_pct,
      dr_spatial_breakdown ({"distal":.., "shaft":.., "proximal":..})

    dr_accuracy_pct is the percentage of grid points whose |diff| falls
    within tolerance_mm -- the per-case scalar that drives the operating-
    envelope cluster view. Spatial breakdown bins axis-0 (U, longitudinal)
    into three equal-width thirds; U's row 0 is distal, the last row is
    proximal (paradigm's align.py orients the proximal end to +Z).

    A shape mismatch between the two grids means U/V weren't held identical
    across the two paradigm invocations -- a real params-propagation bug,
    not something to silently paper over.
    """
    if baseline_grid.shape != perturbed_grid.shape:
        raise ValueError(
            f"dr grid shape mismatch: baseline {baseline_grid.shape} vs "
            f"perturbed {perturbed_grid.shape} -- U/V must be identical "
            "between the clean-baseline and perturbed paradigm invocations"
        )

    diff = perturbed_grid - baseline_grid
    abs_diff = np.abs(diff)

    U = diff.shape[0]
    thirds = np.array_split(np.arange(U), 3)
    spatial_breakdown = {
        "distal": float(abs_diff[thirds[0]].mean()),
        "shaft": float(abs_diff[thirds[1]].mean()),
        "proximal": float(abs_diff[thirds[2]].mean()),
    }

    stats = {
        "dr_rms_mm": float(np.sqrt(np.mean(diff ** 2))),
        "dr_max_abs_mm": float(abs_diff.max()),
        "dr_p95_abs_mm": float(np.percentile(abs_diff, 95)),
        "dr_accuracy_pct": float(100.0 * np.mean(abs_diff <= tolerance_mm)),
        "dr_spatial_breakdown": spatial_breakdown,
    }
    return stats, diff
