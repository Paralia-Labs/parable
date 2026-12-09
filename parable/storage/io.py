"""JSON, NumPy, and CSV manifest writers that create parent directories."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import numpy as np


def write_json(path: Path, data: Any) -> None:
    """Writes data as indented JSON.

    Args:
        path: Destination file path.
        data: JSON-compatible data.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def write_npy(path: Path, array: np.ndarray) -> None:
    """Writes an array in NumPy format.

    Args:
        path: Destination file path.
        array: Array to save.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    np.save(path, array)


def append_manifest_row(path: Path, row: dict[str, Any]) -> None:
    """Appends a row to a CSV file, writing the header when the file is new.

    Args:
        path: CSV file path.
        row: Values keyed by column name.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    is_new_file = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(row.keys()))
        if is_new_file:
            writer.writeheader()
        writer.writerow(row)
