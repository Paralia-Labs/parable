"""
Hosted FastAPI backend for parable — deployed as its own standalone service,
not merged into anything else: generation can run many minutes, and sharing
a single compute lock/queue with unrelated work would stall it.

NOT the same thing as parable.viewer.server (the local stdlib devserver) —
this is the HTTP transport for a hosted deployment, reached only through a
consuming application's own server-side proxy (never directly from a
browser). Both wrap the same RunRegistry (parable.jobs).

Ephemeral by design: runs live in a scratch directory on the container's
local disk, lost on restart — no persistent volume, no database.

Run locally:
    uvicorn parable.io.api:app --reload --port 8090

Deploy:
    Dockerfile + railway.toml at this repo's root ->
    uvicorn parable.io.api:app --host 0.0.0.0 --port $PORT
"""

from __future__ import annotations

import os
import re
import secrets as _secrets_mod
import tempfile
import time
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response

from parable.config import RunConfig
from parable.jobs import RunRegistry
from parable.sweep_config import SweepConfig

_RUN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")
_DATA_ALLOWED_EXTS = {".csv", ".json", ".stl"}
_CONTENT_TYPES = {".csv": "text/csv", ".json": "application/json", ".stl": "application/octet-stream"}

# Ephemeral scratch directory — override via PARABLE_RUNS_DIR if the
# container's default temp location isn't suitable.
_RUNS_DIR = Path(os.environ.get("PARABLE_RUNS_DIR", str(Path(tempfile.gettempdir()) / "parable-runs")))
_registry = RunRegistry(_RUNS_DIR)


def _resolve_within(root: Path, rel_path: str) -> Path | None:
    """Resolve rel_path under root, refusing anything that escapes it."""
    candidate = (root / rel_path.lstrip("/")).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def _make_run_id() -> str:
    return f"run_{int(time.time())}"


# ── internal secret (Website proxy -> Railway, never exposed to the browser;
# same project-shared variable paradigm's own io/api.py already uses) ──────
_INTERNAL_SECRET = os.environ.get("API_INTERNAL_SECRET", "")


def _require_internal(x_internal_secret: str = Header(default="")) -> None:
    if not _INTERNAL_SECRET:
        raise HTTPException(status_code=500, detail="Server misconfigured")
    if not _secrets_mod.compare_digest(x_internal_secret, _INTERNAL_SECRET):
        raise HTTPException(status_code=401, detail="Unauthorized")


# ── CORS ────────────────────────────────────────────────────────────────────
# No default origins. This is an open-source artifact; baking a specific
# deployment's customer-facing origin in as the fallback meant every copy of
# the repo shipped Paralia's allowlist. Deployments set ALLOWED_ORIGINS
# explicitly (Railway already does), and an unset value allows nothing —
# fail closed, since every endpoint here is behind a shared secret anyway.
_origins_raw = os.environ.get("ALLOWED_ORIGINS", "")
ALLOWED_ORIGINS = [o.strip() for o in _origins_raw.split(",") if o.strip()]

# ── app ─────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Parable API",
    version="0.1.0",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


# ── endpoints ────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"ok": True}


@app.get("/runs")
def list_runs(_: None = Depends(_require_internal)):
    return _registry.list_runs()


@app.post("/runs")
async def create_run(request: Request, _: None = Depends(_require_internal)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = dict(body)
    body.setdefault("run_id", _make_run_id())
    if not _RUN_ID_RE.match(body["run_id"]):
        return JSONResponse(
            {"error": "run_id must contain only letters, digits, '.', '_', '-'"}, status_code=400
        )
    body["output_root"] = str(_registry.output_root)
    try:
        cfg = RunConfig.model_validate(body)
        run_id = _registry.enqueue(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return {"run_id": run_id}


@app.post("/sweeps")
async def create_sweep(request: Request, _: None = Depends(_require_internal)):
    try:
        body = await request.json()
    except Exception:
        body = {}
    body = dict(body)
    body.setdefault("run_id", _make_run_id())
    if not _RUN_ID_RE.match(body["run_id"]):
        return JSONResponse(
            {"error": "run_id must contain only letters, digits, '.', '_', '-'"}, status_code=400
        )
    body["output_root"] = str(_registry.output_root)
    try:
        cfg = SweepConfig.model_validate(body)
        run_id = _registry.enqueue(cfg)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)
    return {"run_id": run_id}


@app.get("/runs/{run_id}/status")
def run_status(run_id: str, _: None = Depends(_require_internal)):
    try:
        return _registry.status(run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="not found")


@app.post("/runs/{run_id}/cancel")
def cancel_run(run_id: str, _: None = Depends(_require_internal)):
    try:
        _registry.cancel(run_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="not found")
    return {"ok": True}


@app.delete("/runs/{run_id}")
def delete_run(run_id: str, _: None = Depends(_require_internal)):
    _registry.delete(run_id)
    return {"ok": True}


@app.get("/runs/{run_id}/data/{path:path}")
def run_data(run_id: str, path: str, _: None = Depends(_require_internal)):
    if not _RUN_ID_RE.match(run_id):
        raise HTTPException(status_code=404, detail="not found")
    if Path(path).suffix not in _DATA_ALLOWED_EXTS:
        raise HTTPException(status_code=404, detail="not found")
    run_dir = _registry.output_root / run_id
    resolved = _resolve_within(run_dir, path)
    if resolved is None or not resolved.is_file():
        raise HTTPException(status_code=404, detail="not found")
    ctype = _CONTENT_TYPES.get(resolved.suffix, "application/octet-stream")
    return Response(content=resolved.read_bytes(), media_type=ctype)
