"""Comparison of dR fields between a perturbed scan and its clean baseline."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np


def load_dr_grid(heatmap_json_path: Path) -> tuple[np.ndarray, int, int]:
    """Reads the dR grid from a paradigm heatmap JSON file.

    Args:
        heatmap_json_path: Heatmap file saved with intermediates.

    Returns:
        dR grid shaped (U, V), U, and V.
    """
    with heatmap_json_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    U = int(data["U"])
    V = int(data["V"])
    return np.asarray(data["dr"], dtype=np.float64).reshape(U, V), U, V


def compute_field_metrics(
    baseline_grid: np.ndarray, perturbed_grid: np.ndarray, tolerance_mm: float
) -> tuple[dict, np.ndarray]:
    """Compares the dR field of a perturbed scan with its clean baseline.

    The baseline is the same limb after pose perturbation and before defects.
    Rows are split into equal thirds; row 0 is distal.

    Args:
        baseline_grid: Baseline dR, shape (U, V).
        perturbed_grid: Perturbed dR, shape (U, V).
        tolerance_mm: Threshold for `dr_accuracy_pct`.

    Returns:
        Statistics (`dr_rms_mm`, `dr_max_abs_mm`, `dr_p95_abs_mm`,
        `dr_accuracy_pct`, `dr_spatial_breakdown`) and the difference grid.

    Raises:
        ValueError: If the grid shapes differ.
    """
    if baseline_grid.shape != perturbed_grid.shape:
        raise ValueError(
            f"dr grid shape mismatch: baseline {baseline_grid.shape} vs "
            f"perturbed {perturbed_grid.shape} -- U/V must be identical "
            "between the clean-baseline and perturbed paradigm invocations"
        )
    difference = perturbed_grid - baseline_grid
    absolute_difference = np.abs(difference)
    distal_rows, shaft_rows, proximal_rows = np.array_split(np.arange(difference.shape[0]), 3)
    statistics = {
        "dr_rms_mm": float(np.sqrt(np.mean(difference**2))),
        "dr_max_abs_mm": float(absolute_difference.max()),
        "dr_p95_abs_mm": float(np.percentile(absolute_difference, 95)),
        "dr_accuracy_pct": float(100.0 * np.mean(absolute_difference <= tolerance_mm)),
        "dr_spatial_breakdown": {
            "distal": float(absolute_difference[distal_rows].mean()),
            "shaft": float(absolute_difference[shaft_rows].mean()),
            "proximal": float(absolute_difference[proximal_rows].mean()),
        },
    }
    return statistics, difference
