from __future__ import annotations

import time
from pathlib import Path

from parable.types import ParadigmResult


def run_paradigm(mesh_path: Path, case_id: str, mode: str = "stub") -> ParadigmResult:
    """Run Paradigm through its stable public API.

    For real integration, implement `paradigm.api` and change mode to `api`.
    This module is the only place in parable that should know how to call paradigm.
    """
    start = time.perf_counter()

    if mode == "api":
        from paradigm.api import ParadigmInput, run_scan_pipeline  # type: ignore

        result = run_scan_pipeline(ParadigmInput(mesh_path=mesh_path, case_id=case_id))
        return ParadigmResult(
            success=result.success,
            recovered_origin=result.origin,
            recovered_axis=result.primary_axis,
            failure_stage=result.failure_stage,
            failure_reason=result.failure_reason,
            runtime_seconds=time.perf_counter() - start,
            artifacts=getattr(result, "artifacts", {}),
            raw_metrics=getattr(result, "metrics", {}),
        )

    # Stub returns a deliberate imperfect estimate so metrics plumbing is testable.
    return ParadigmResult(
        success=True,
        recovered_origin=(0.0, 0.0, 0.0),
        recovered_axis=(0.0, 0.0, 1.0),
        runtime_seconds=time.perf_counter() - start,
        raw_metrics={"mode": "stub"},
    )
