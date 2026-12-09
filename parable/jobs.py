"""In-memory job queue and run listing shared by the local viewer server and the hosted API.

Job state is lost on restart. Finished runs are listed from disk as "done".
One worker thread runs one job at a time.
"""

from __future__ import annotations

import json
import queue
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from parable.config import RunConfig
from parable.pipeline import run_config, run_sweep
from parable.sweep_config import SweepConfig, expand_sweep

TERMINAL_STATUSES = {"done", "failed", "canceled"}


class RunRegistry:
    """Queue, progress, cancellation, and deletion of runs under one output directory."""

    def __init__(self, output_root: Path):
        """Starts the worker thread.

        Args:
            output_root: Directory holding one subdirectory per run.
        """
        self.output_root = Path(output_root)
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._stopped_events: dict[str, threading.Event] = {}
        self._queue: queue.Queue[RunConfig | SweepConfig] = queue.Queue()
        self._worker = threading.Thread(target=self._worker_loop, daemon=True)
        self._worker.start()

    def _read_disk_run_summary(self, run_dir: Path) -> dict[str, Any]:
        """Builds a "done" status entry from a run directory's files."""
        run_meta: dict[str, Any] = {}
        meta_path = run_dir / "run_meta.json"
        if meta_path.is_file():
            run_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        with (run_dir / "manifest.csv").open(encoding="utf-8") as f:
            completed = max(0, sum(1 for _ in f) - 1)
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
        """Lists runs on disk and in the queue, oldest first.

        Returns:
            One status dict per run. Unreadable run directories are skipped.
        """
        runs: dict[str, dict[str, Any]] = {}
        if self.output_root.is_dir():
            for run_dir in self.output_root.iterdir():
                if run_dir.is_dir() and (run_dir / "manifest.csv").is_file():
                    try:
                        runs[run_dir.name] = self._read_disk_run_summary(run_dir)
                    except (OSError, json.JSONDecodeError):
                        continue
        with self._lock:
            for run_id, job in self._jobs.items():
                entry = runs.get(run_id, {"run_id": run_id, "created_at": job["created_at"]})
                entry.update(
                    {
                        "status": job["status"],
                        "completed": job["completed"],
                        "total": job["total"],
                        "current_case": job["current_case"],
                        "error": job["error"],
                        "paradigm_mode": job.get("paradigm_mode"),
                    }
                )
                runs[run_id] = entry
        return sorted(runs.values(), key=lambda run: run.get("created_at", 0))

    def status(self, run_id: str) -> dict[str, Any]:
        """Returns the status of one run.

        Args:
            run_id: Run identifier.

        Returns:
            The status dict.

        Raises:
            KeyError: If the run is neither queued nor on disk.
        """
        with self._lock:
            if run_id in self._jobs:
                return {"run_id": run_id, **self._jobs[run_id]}
        run_dir = self.output_root / run_id
        if (run_dir / "manifest.csv").is_file():
            return self._read_disk_run_summary(run_dir)
        raise KeyError(run_id)

    def enqueue(self, config: RunConfig | SweepConfig) -> str:
        """Queues a run or sweep.

        Args:
            config: Run or sweep configuration.

        Returns:
            The run identifier.

        Raises:
            ValueError: If the run identifier is already queued or running.
        """
        run_id = config.run_id
        total = len(expand_sweep(config)) if isinstance(config, SweepConfig) else config.num_cases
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
                "paradigm_mode": config.paradigm.mode,
                "created_at": time.time(),
            }
            self._cancel_events[run_id] = threading.Event()
            self._stopped_events[run_id] = threading.Event()
        self._queue.put(config)
        return run_id

    def cancel(self, run_id: str) -> None:
        """Cancels a queued run, or stops a running one before its next case.

        Args:
            run_id: Run identifier.

        Raises:
            KeyError: If the run is not in the queue.
        """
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
        """Cancels a run and removes its directory.

        A running job finishes its current case first; the wait is bounded at
        15 s, after which the directory is removed regardless.

        Args:
            run_id: Run identifier.
        """
        with self._lock:
            job = self._jobs.pop(run_id, None)
            cancel_event = self._cancel_events.pop(run_id, None)
            stopped_event = self._stopped_events.pop(run_id, None)
        if cancel_event is not None:
            cancel_event.set()
        if job is not None and job["status"] == "running" and stopped_event is not None:
            stopped_event.wait(timeout=15.0)
        run_dir = self.output_root / run_id
        if not run_dir.is_dir():
            return
        try:
            shutil.rmtree(run_dir)
        except OSError:
            # Retry once for transient Windows file locks.
            time.sleep(0.5)
            try:
                shutil.rmtree(run_dir)
            except OSError:
                pass

    def _worker_loop(self) -> None:
        """Runs queued jobs in order, recording progress and final status."""
        while True:
            config = self._queue.get()
            run_id = config.run_id
            with self._lock:
                job = self._jobs.get(run_id)
                cancel_event = self._cancel_events.get(run_id)
                stopped_event = self._stopped_events.get(run_id)
                if job is None or job["status"] != "queued" or cancel_event is None:
                    continue
                job["status"] = "running"

            def on_progress(completed: int, total: int, case_id: str, _run_id=run_id) -> None:
                with self._lock:
                    progressing_job = self._jobs.get(_run_id)
                    if progressing_job is not None:
                        progressing_job["completed"] = completed
                        progressing_job["current_case"] = case_id

            try:
                try:
                    runner = run_sweep if isinstance(config, SweepConfig) else run_config
                    runner(config, on_progress=on_progress, should_cancel=cancel_event.is_set)
                    with self._lock:
                        job = self._jobs.get(run_id)
                        if job is not None:
                            job["status"] = "canceled" if cancel_event.is_set() else "done"
                except Exception as e:
                    with self._lock:
                        job = self._jobs.get(run_id)
                        if job is not None:
                            job["status"] = "failed"
                            job["error"] = str(e)
            finally:
                # delete() may be waiting on this event even after removing the job.
                if stopped_event is not None:
                    stopped_event.set()
