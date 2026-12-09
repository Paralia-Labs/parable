"""Hosted FastAPI server for parable runs, called only by the Website proxy.

Runs live in `PARABLE_RUNS_DIR` (default: a temporary directory) and are lost
on restart. Run with `uvicorn parable.io.api:app --port 8090`.
"""

from __future__ import annotations

import os
import secrets
import tempfile
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from parable.config import RunConfig
from parable.jobs import RunRegistry
from parable.run_requests import enqueue_request, resolve_run_file
from parable.sweep_config import SweepConfig

_CONTENT_TYPE_BY_EXTENSION = {
    ".csv": "text/csv",
    ".json": "application/json",
    ".stl": "application/octet-stream",
}
_RUNS_DIR = Path(
    os.environ.get("PARABLE_RUNS_DIR", str(Path(tempfile.gettempdir()) / "parable-runs"))
)
_INTERNAL_SECRET = os.environ.get("API_INTERNAL_SECRET", "")
ALLOWED_ORIGINS = [
    origin.strip() for origin in os.environ.get("ALLOWED_ORIGINS", "").split(",") if origin.strip()
]

_registry = RunRegistry(_RUNS_DIR)

app = FastAPI(title="Parable API", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


def _require_internal_secret(x_internal_secret: str = Header(default="")) -> None:
    """Rejects requests without the internal secret header.

    Args:
        x_internal_secret: Value of the `X-Internal-Secret` header.

    Raises:
        HTTPException: 500 when no secret is configured, 401 on mismatch.
    """
    if not _INTERNAL_SECRET:
        raise HTTPException(status_code=500, detail="Server misconfigured")
    if not secrets.compare_digest(x_internal_secret, _INTERNAL_SECRET):
        raise HTTPException(status_code=401, detail="Unauthorized")


async def _enqueue(
    request: Request, config_type: type[RunConfig] | type[SweepConfig]
) -> dict | JSONResponse:
    """Queues the request body as a run or sweep; returns a JSON 400 on invalid input."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    try:
        return {"run_id": enqueue_request(_registry, body, config_type)}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=400)


@app.get("/health")
def health() -> dict:
    """Reports that the service is running."""
    return {"ok": True}


@app.get("/runs")
def list_runs(_: None = Depends(_require_internal_secret)) -> list[dict]:
    """Lists runs on disk and in the queue."""
    return _registry.list_runs()


@app.post("/runs", response_model=None)
async def create_run(
    request: Request, _: None = Depends(_require_internal_secret)
) -> dict | JSONResponse:
    """Queues a run from a partial RunConfig body."""
    return await _enqueue(request, RunConfig)


@app.post("/sweeps", response_model=None)
async def create_sweep(
    request: Request, _: None = Depends(_require_internal_secret)
) -> dict | JSONResponse:
    """Queues a sweep from a partial SweepConfig body."""
    return await _enqueue(request, SweepConfig)


@app.get("/runs/{run_id}/status")
def run_status(run_id: str, _: None = Depends(_require_internal_secret)) -> dict:
    """Returns the status of one run, or 404."""
    try:
        return _registry.status(run_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="not found") from e


@app.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, _: None = Depends(_require_internal_secret)) -> dict:
    """Cancels a queued or running run, or 404."""
    try:
        _registry.cancel(run_id)
    except KeyError as e:
        raise HTTPException(status_code=404, detail="not found") from e
    return {"ok": True}


@app.delete("/runs/{run_id}")
def delete_run(run_id: str, _: None = Depends(_require_internal_secret)) -> dict:
    """Cancels a run and removes its directory."""
    _registry.delete(run_id)
    return {"ok": True}


@app.get("/runs/{run_id}/data/{path:path}")
def run_data(run_id: str, path: str, _: None = Depends(_require_internal_secret)) -> Response:
    """Returns one .csv, .json, or .stl file from a run directory, or 404."""
    resolved = resolve_run_file(_registry, run_id, path)
    if resolved is None or not resolved.is_file():
        raise HTTPException(status_code=404, detail="not found")
    return Response(
        content=resolved.read_bytes(),
        media_type=_CONTENT_TYPE_BY_EXTENSION.get(resolved.suffix, "application/octet-stream"),
    )
