"""Request handling shared by the local viewer server and the hosted API."""

from __future__ import annotations

import re
import time
from pathlib import Path

from parable.config import RunConfig
from parable.jobs import RunRegistry
from parable.sweep_config import SweepConfig

RUN_ID_PATTERN = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
DATA_FILE_EXTENSIONS = {".csv", ".json", ".stl"}
INVALID_RUN_ID_MESSAGE = "run_id must contain only letters, digits, '.', '_', '-'"


def resolve_within(root: Path, relative_path: str) -> Path | None:
    """Resolves a path under a root directory.

    Args:
        root: Directory the result must stay inside.
        relative_path: Path relative to `root`.

    Returns:
        The resolved path, or None when it leaves `root`.
    """
    candidate = (root / relative_path.lstrip("/")).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def resolve_run_file(registry: RunRegistry, run_id: str, relative_path: str) -> Path | None:
    """Resolves a .csv, .json, or .stl file inside a run directory.

    Args:
        registry: Registry whose output root holds the run.
        run_id: Run identifier.
        relative_path: File path relative to the run directory.

    Returns:
        The resolved path, or None for an invalid run ID, extension, or path.
    """
    if not RUN_ID_PATTERN.match(run_id) or Path(relative_path).suffix not in DATA_FILE_EXTENSIONS:
        return None
    return resolve_within(registry.output_root / run_id, relative_path)


def enqueue_request(
    registry: RunRegistry, body: dict, config_type: type[RunConfig] | type[SweepConfig]
) -> str:
    """Validates a request body as a run or sweep configuration and queues it.

    A missing `run_id` defaults to `run_<unix time>`. `output_root` is forced
    to the registry's output root.

    Args:
        registry: Registry that runs the job.
        body: Partial configuration from the request.
        config_type: RunConfig or SweepConfig.

    Returns:
        The run identifier.

    Raises:
        ValueError: If the run ID is invalid or already active.
        pydantic.ValidationError: If the configuration is invalid.
    """
    body = dict(body)
    body.setdefault("run_id", f"run_{int(time.time())}")
    if not RUN_ID_PATTERN.match(body["run_id"]):
        raise ValueError(INVALID_RUN_ID_MESSAGE)
    body["output_root"] = str(registry.output_root)
    return registry.enqueue(config_type.model_validate(body))
