"""Paradigm invocation: batch API through paralia_sdk, or a local stub."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from paralia_sdk.geometry import read_mesh
from paralia_sdk.paradigm_client import ParadigmClient

from parable.types import ParadigmResult

_PARADIGM_BATCH_API_URL = os.environ.get("PARADIGM_BATCH_API_URL", "http://localhost:8091")

_client_singleton: ParadigmClient | None = None


def _client() -> ParadigmClient:
    """Returns the process-wide client for `PARADIGM_BATCH_API_URL`, created on first use."""
    global _client_singleton
    if _client_singleton is None:
        _client_singleton = ParadigmClient(_PARADIGM_BATCH_API_URL)
    return _client_singleton


def run_paradigm(
    mesh_path: Path | None = None,
    mesh: Any = None,
    case_id: str = "",
    mode: str = "stub",
    save_intermediates: bool = False,
    output_dir: Path | None = None,
    sdf_backend: str = "pysdf",
) -> ParadigmResult:
    """Runs paradigm on one mesh. Failures are returned, not raised.

    "api" calls the batch API; adapter errors such as an unreachable service
    return `failure_stage="adapter"`. "stub" returns origin (0, 0, 0) and axis
    (0, 0, 1) without calling paradigm.

    Args:
        mesh_path: Mesh file. Ignored when `mesh` is given.
        mesh: In-memory mesh.
        case_id: Case identifier, also used in the heatmap file name.
        mode: "api" or "stub".
        save_intermediates: Whether to request and save the heatmap.
        output_dir: Directory for the heatmap.
        sdf_backend: Paradigm SDF backend.

    Returns:
        The paradigm result.
    """
    start_time = time.perf_counter()

    if mode == "api":
        try:
            resolved_mesh = mesh if mesh is not None else read_mesh(str(mesh_path))
            result = _client().run_pipeline(
                resolved_mesh,
                case_id=case_id,
                sdf_backend=sdf_backend,
                should_include_heatmap=save_intermediates,
            )
            artifacts: dict = {}
            if save_intermediates and result.heatmap is not None:
                if output_dir is None:
                    raise ValueError("output_dir is required when save_intermediates=True")
                output_dir.mkdir(parents=True, exist_ok=True)
                heatmap_path = output_dir / f"{case_id}_heatmap.json"
                with open(heatmap_path, "w") as f:
                    json.dump(result.heatmap, f)
                artifacts = {"heatmap_json": str(heatmap_path)}
            return ParadigmResult(
                success=result.success,
                recovered_origin=result.origin,
                recovered_axis=result.primary_axis,
                failure_stage=result.failure_stage,
                failure_reason=result.failure_reason,
                runtime_seconds=time.perf_counter() - start_time,
                artifacts=artifacts,
                raw_metrics=result.metrics,
                cap_detected=result.metrics.get("cap_detected"),
            )
        except Exception as e:
            return ParadigmResult(
                success=False,
                recovered_origin=None,
                recovered_axis=None,
                failure_stage="adapter",
                failure_reason=str(e),
                runtime_seconds=time.perf_counter() - start_time,
            )

    return ParadigmResult(
        success=True,
        recovered_origin=(0.0, 0.0, 0.0),
        recovered_axis=(0.0, 0.0, 1.0),
        runtime_seconds=time.perf_counter() - start_time,
        raw_metrics={"mode": "stub"},
        cap_detected=True,
    )
