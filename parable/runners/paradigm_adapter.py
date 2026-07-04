from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

from parable.types import ParadigmResult


def run_paradigm(mesh_path: Path, case_id: str, mode: str = "stub",
                 save_intermediates: bool = False,
                 output_dir: Optional[Path] = None,
                 params=None) -> ParadigmResult:
    """Run Paradigm through its stable public API (`paradigm.api`).

    This module is the only place in parable that should know how to call
    paradigm. `mode="api"` genuinely calls into paradigm.api — on this
    machine (no pysdf), every case lands as
    `success=False, failure_stage="sdf"` rather than crashing, since
    paradigm.api never raises.

    `mode="stub"` (default) is not legacy scaffolding: since paradigm's
    `pysdf` dependency can't build here at all, it's the only way to exercise
    the rest of the harness (generation, perturbation, ground truth, manifest
    writing) locally, independent of paradigm's availability.
    """
    start = time.perf_counter()

    if mode == "api":
        try:
            from paradigm.api import ParadigmInput, run_scan_pipeline, PipelineParams

            result = run_scan_pipeline(ParadigmInput(
                mesh_path=mesh_path, case_id=case_id,
                params=params or PipelineParams(),
                save_intermediates=save_intermediates,
                output_dir=output_dir,
            ))
            return ParadigmResult(
                success=result.success,
                recovered_origin=result.origin,
                recovered_axis=result.primary_axis,
                failure_stage=result.failure_stage,
                failure_reason=result.failure_reason,
                runtime_seconds=time.perf_counter() - start,
                artifacts=result.artifacts,
                raw_metrics=result.metrics,
            )
        except Exception as exc:
            # e.g. paradigm isn't installed at all — don't let one case's
            # adapter failure abort the whole harness run.
            return ParadigmResult(
                success=False,
                recovered_origin=None,
                recovered_axis=None,
                failure_stage="adapter",
                failure_reason=str(exc),
                runtime_seconds=time.perf_counter() - start,
            )

    # Stub returns a deliberate imperfect estimate so metrics plumbing is testable.
    return ParadigmResult(
        success=True,
        recovered_origin=(0.0, 0.0, 0.0),
        recovered_axis=(0.0, 0.0, 1.0),
        runtime_seconds=time.perf_counter() - start,
        raw_metrics={"mode": "stub"},
    )
