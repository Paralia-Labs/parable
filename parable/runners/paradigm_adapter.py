from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Optional

from paralia_sdk.geometry import read_mesh
from paralia_sdk.paradigm_client import ParadigmClient

from parable.types import ParadigmResult

# One client per process, pointed at whatever paradigm batch API this
# machine should talk to — a locally-run `uvicorn paradigm.io.batch_api:app`
# during dev, or a deployed instance in hosted mode. Never hardcode a URL
# here; every caller of run_paradigm(mode="api") is expected to have this
# set, the same way API_INTERNAL_SECRET is expected to be set.
_PARADIGM_BATCH_API_URL = os.environ.get("PARADIGM_BATCH_API_URL", "http://localhost:8091")

_client_singleton: Optional[ParadigmClient] = None


def _client() -> ParadigmClient:
    """
    The process-wide paradigm client, built on first use.

    Constructed lazily rather than at import time: `mode="stub"` never touches
    paradigm at all, and importing this module shouldn't reach for a service
    URL that a stub-mode or offline user has no reason to have configured.
    """
    global _client_singleton
    if _client_singleton is None:
        _client_singleton = ParadigmClient(_PARADIGM_BATCH_API_URL)
    return _client_singleton


def run_paradigm(mesh_path: Optional[Path] = None, mesh: Any = None, case_id: str = "",
                 mode: str = "stub",
                 save_intermediates: bool = False,
                 output_dir: Optional[Path] = None,
                 sdf_backend: str = "pysdf") -> ParadigmResult:
    """Run Paradigm through its network batch API (`paralia_sdk.ParadigmClient`).

    This module is the only place in parable that should know how to call
    paradigm. `mode="api"` genuinely calls paradigm's deployed/local batch
    service over HTTP — parable no longer has paradigm's source available to
    import (it's a proprietary sibling app, parable is open source), so this
    replaced an earlier in-process `paradigm.api` call with an HTTP one
    against the exact same underlying pipeline. Same never-raises contract:
    a paradigm-side failure (e.g. the service is unreachable, or the pipeline
    itself fails) comes back as `success=False, failure_stage=...` rather
    than an exception, matching `paradigm.api.run_scan_pipeline`'s own
    behavior — a batch harness calling this hundreds of times shouldn't have
    to wrap every call in its own try/except.

    `mode="stub"` (default) is not legacy scaffolding: it's the only way to
    exercise the rest of the harness (generation, perturbation, ground truth,
    manifest writing) without a paradigm service reachable at all (e.g. no
    `PARADIGM_BATCH_API_URL` running locally).

    Exactly one of `mesh_path`/`mesh` should be given — `mesh` skips the disk
    round trip entirely, used for the in-memory clean-baseline invocation in
    `cli.py::_run_one_case` (see parable/CLAUDE.md's "Validation metrics --
    design"). The old in-process contract also accepted an explicit `params`
    (a `PipelineParams`) that, when given, overrode `sdf_backend` entirely —
    dropped here since no caller in this codebase ever passed one (confirmed
    via grep across the whole repo before removing it); `sdf_backend` is the
    only pipeline knob the network API takes.
    """
    start = time.perf_counter()

    if mode == "api":
        try:
            resolved_mesh = mesh if mesh is not None else read_mesh(str(mesh_path))
            result = _client().run_pipeline(
                resolved_mesh, case_id=case_id, sdf_backend=sdf_backend,
                include_heatmap=save_intermediates,
            )
            artifacts: dict = {}
            if save_intermediates and result.heatmap is not None:
                if output_dir is None:
                    raise ValueError("output_dir is required when save_intermediates=True")
                output_dir.mkdir(parents=True, exist_ok=True)
                heatmap_path = output_dir / f"{case_id}_heatmap.json"
                with open(heatmap_path, "w") as fh:
                    json.dump(result.heatmap, fh)
                artifacts = {"heatmap_json": str(heatmap_path)}
            return ParadigmResult(
                success=result.success,
                recovered_origin=result.origin,
                recovered_axis=result.primary_axis,
                failure_stage=result.failure_stage,
                failure_reason=result.failure_reason,
                runtime_seconds=time.perf_counter() - start,
                artifacts=artifacts,
                raw_metrics=result.metrics,
                cap_detected=result.metrics.get("cap_detected"),
            )
        except Exception as exc:
            # e.g. the paradigm batch service isn't reachable at all — don't
            # let one case's adapter failure abort the whole harness run.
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
