"""
RunRegistry — an in-memory job queue + run listing shared by the local
devserver (`viewer/server.py`) and the hosted API (`io/api.py`). Both just
need "list existing runs", "start a new one and track its progress",
"cancel", "delete" — this is the one place that logic lives, so neither
transport reimplements it.

Ephemeral by design (matches paradigm's own hosted `_uploads` dict
precedent): job state lives in memory only, cleared on process restart.
Already-finished runs are still discoverable from disk (`output_root`'s
subdirectories) even after a restart wipes the in-memory job history — they
just report as "done" by default, since there's no on-disk marker of a
terminal status beyond "does manifest.csv exist" (accepted trade-off of
staying ephemeral rather than adding a status file).

Only one generation runs at a time — `enqueue()` pushes onto a queue.Queue
a single background worker thread drains, so concurrent requests wait their
turn rather than erroring or running concurrently (mirrors paradigm's single
global `asyncio.Lock()` compute-serialization).
"""

from __future__ import annotations

import json
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any, Callable

from parable.cli import run_config, run_sweep
from parable.config import RunConfig
from parable.sweep_config import SweepConfig, expand_sweep

TERMINAL_STATUSES = {"done", "failed", "canceled"}


class RunRegistry:
    def __init__(self, output_root: Path):
        self.output_root = Path(output_root)
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._stopped_events: dict[str, threading.Event] = {}
        self._queue: "queue.Queue[RunConfig | SweepConfig]" = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    # ── run listing ─────────────────────────────────────────────────────

    def _read_disk_run_summary(self, run_dir: Path) -> dict[str, Any]:
        run_meta: dict[str, Any] = {}
        meta_path = run_dir / "run_meta.json"
        if meta_path.is_file():
            run_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        with (run_dir / "manifest.csv").open(encoding="utf-8") as f:
            completed = max(0, sum(1 for _ in f) - 1)  # minus header row
        return {
            "run_id": run_dir.name,
            "status": "done",
            "completed": completed,
            "total": run_meta.get("num_cases", completed),
            "current_case": None,
            "error": None,
            "paradigm_mode": run_meta.get("paradigm_mode"),
            "created_at": run_dir.stat().st_mtime,
        }

    def list_runs(self) -> list[dict[str, Any]]:
        runs: dict[str, dict[str, Any]] = {}
        if self.output_root.is_dir():
            for d in self.output_root.iterdir():
                if d.is_dir() and (d / "manifest.csv").is_file():
                    try:
                        runs[d.name] = self._read_disk_run_summary(d)
                    except (OSError, json.JSONDecodeError):
                        continue  # skip a dir mid-write or corrupted, rather than 500 the whole list
        with self._lock:
            for run_id, job in self._jobs.items():
                entry = runs.get(run_id, {"run_id": run_id, "created_at": job["created_at"]})
                entry.update({
                    "status": job["status"],
                    "completed": job["completed"],
                    "total": job["total"],
                    "current_case": job["current_case"],
                    "error": job["error"],
                    "paradigm_mode": job.get("paradigm_mode"),
                })
                runs[run_id] = entry
        return sorted(runs.values(), key=lambda r: r.get("created_at", 0))

    def status(self, run_id: str) -> dict[str, Any]:
        with self._lock:
            if run_id in self._jobs:
                return {"run_id": run_id, **self._jobs[run_id]}
        run_dir = self.output_root / run_id
        if (run_dir / "manifest.csv").is_file():
            return self._read_disk_run_summary(run_dir)
        raise KeyError(run_id)

    # ── job control ─────────────────────────────────────────────────────

    def enqueue(self, cfg: RunConfig | SweepConfig) -> str:
        run_id = cfg.run_id
        total = len(expand_sweep(cfg)) if isinstance(cfg, SweepConfig) else cfg.num_cases
        with self._lock:
            existing = self._jobs.get(run_id)
            if existing is not None and existing["status"] not in TERMINAL_STATUSES:
                raise ValueError(f"run_id {run_id!r} is already queued or running")
            self._jobs[run_id] = {
                "status": "queued",
                "completed": 0,
                "total": total,
                "current_case": None,
                "error": None,
                "paradigm_mode": cfg.paradigm.mode,
                "created_at": time.time(),
            }
            self._cancel_events[run_id] = threading.Event()
            self._stopped_events[run_id] = threading.Event()
        self._queue.put(cfg)
        return run_id

    def cancel(self, run_id: str) -> None:
        with self._lock:
            job = self._jobs.get(run_id)
            if job is None:
                raise KeyError(run_id)
            if job["status"] == "queued":
                job["status"] = "canceled"
        event = self._cancel_events.get(run_id)
        if event is not None:
            event.set()

    def delete(self, run_id: str) -> None:
        with self._lock:
            job = self._jobs.pop(run_id, None)
            cancel_event = self._cancel_events.pop(run_id, None)
            stopped_event = self._stopped_events.pop(run_id, None)
        if cancel_event is not None:
            cancel_event.set()
        if job is not None and job["status"] == "running" and stopped_event is not None:
            # should_cancel() is only checked *between* cases, not mid-case —
            # without waiting here, the worker can keep writing into a
            # directory we're about to remove, resurrecting a corrupt
            # partial run after "delete" already reported success. Bounded:
            # if a single case is still running past this timeout (e.g. a
            # slow mode="api" case), proceed anyway rather than blocking the
            # request indefinitely — best-effort, not a hard guarantee.
            stopped_event.wait(timeout=15.0)
        run_dir = self.output_root / run_id
        if not run_dir.is_dir():
            return
        try:
            shutil.rmtree(run_dir)
        except OSError:
            # Last-resort defense for whatever the wait above didn't catch
            # (e.g. a Windows file lock during local dev — POSIX is more
            # permissive about unlinking open files). Retry once, then give
            # up quietly rather than raising — the run is unreachable via
            # the registry either way now, so a stray directory left behind
            # isn't user-visible.
            time.sleep(0.5)
            try:
                shutil.rmtree(run_dir)
            except OSError:
                pass

    # ── worker ──────────────────────────────────────────────────────────

    def _worker_loop(self) -> None:
        while True:
            cfg = self._queue.get()
            run_id = cfg.run_id
            with self._lock:
                job = self._jobs.get(run_id)
                cancel_event = self._cancel_events.get(run_id)
                stopped_event = self._stopped_events.get(run_id)
                if job is None or job["status"] != "queued" or cancel_event is None:
                    continue  # canceled/deleted before the worker got to it
                job["status"] = "running"

            def on_progress(done: int, total: int, case_id: str, _run_id=run_id) -> None:
                with self._lock:
                    j = self._jobs.get(_run_id)
                    if j is not None:
                        j["completed"] = done
                        j["current_case"] = case_id

            try:
                try:
                    runner = run_sweep if isinstance(cfg, SweepConfig) else run_config
                    runner(cfg, on_progress=on_progress, should_cancel=cancel_event.is_set)
                    with self._lock:
                        job = self._jobs.get(run_id)
                        if job is not None:
                            job["status"] = "canceled" if cancel_event.is_set() else "done"
                except Exception as exc:
                    with self._lock:
                        job = self._jobs.get(run_id)
                        if job is not None:
                            job["status"] = "failed"
                            job["error"] = str(exc)
            finally:
                # Always signal, even if the job was deleted mid-run (job is
                # None above) — delete() may be blocked on this exact event.
                if stopped_event is not None:
                    stopped_event.set()
