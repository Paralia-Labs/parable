from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Optional

from parable.types import ParadigmResult


def run_paradigm(mesh_path: Optional[Path] = None, mesh: Any = None, case_id: str = "",
                 mode: str = "stub",
                 save_intermediates: bool = False,
                 output_dir: Optional[Path] = None,
                 sdf_backend: str = "pysdf",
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

    Exactly one of `mesh_path`/`mesh` should be given (mirrors
    `paradigm.api.ParadigmInput`'s own mesh_path/mesh duality) — `mesh` skips
    the disk round trip entirely, used for the in-memory clean-baseline
    invocation in `cli.py::_run_one_case` (see parable/CLAUDE.md's
    "Validation metrics -- design").

    `sdf_backend` is ignored when an explicit `params` is given (params wins).
    Otherwise a `PipelineParams(sdf_backend=sdf_backend)` is built here, so
    callers (cli.py) never need to import paradigm.api types directly.
    """
    start = time.perf_counter()

    if mode == "api":
        try:
            from paradigm.api import ParadigmInput, run_scan_pipeline, PipelineParams

            result = run_scan_pipeline(ParadigmInput(
                mesh_path=mesh_path, mesh=mesh, case_id=case_id,
                params=params or PipelineParams(sdf_backend=sdf_backend),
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
                cap_detected=result.metrics.get("cap_detected"),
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

    # Stub returns a deliberate imperfect estimate so metrics plumbing is
    # testable — cap_detected is fixed True (rather than None) for the same
    # reason: keeps stub-mode output fully populated, not full of None-guards.
    return ParadigmResult(
        success=True,
        recovered_origin=(0.0, 0.0, 0.0),
        recovered_axis=(0.0, 0.0, 1.0),
        runtime_seconds=time.perf_counter() - start,
        raw_metrics={"mode": "stub"},
        cap_detected=True,
    )
