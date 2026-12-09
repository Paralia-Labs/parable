"""Local server for the parable viewer, using only the standard library.

Routes:

| Route | Response |
|---|---|
| `GET /` and static paths | Viewer files from `static/` |
| `GET /design-system/<path>` | Files from `static/design-system/` |
| `GET /data/<run_id>/<path>` | A run's .csv, .json, or .stl file |
| `GET /api/initial-run` | `{"run_id"}` of the run to open first, or null |
| `GET /api/runs` | All runs on disk and in the queue |
| `POST /api/runs`, `POST /api/sweeps` | Queue a run or sweep; returns `{"run_id"}` |
| `GET /api/runs/<id>/status` | Status of one run |
| `POST /api/runs/<id>/cancel` | Cancel a run |
| `DELETE /api/runs/<id>` | Cancel and delete a run |

Started by `parable viewer`.
"""

from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from parable.config import RunConfig
from parable.jobs import RunRegistry
from parable.run_requests import enqueue_request, resolve_run_file, resolve_within
from parable.sweep_config import SweepConfig

_VIEWER_DIR = Path(__file__).resolve().parent / "static"
_DESIGN_SYSTEM_DIR = _VIEWER_DIR / "design-system"
_DESIGN_SYSTEM_PREFIX = "/design-system/"
_DATA_PREFIX = "/data/"

_CONTENT_TYPE_BY_EXTENSION = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".csv": "text/csv",
    ".svg": "image/svg+xml",
    ".stl": "application/octet-stream",
}

_STATUS_PATH = re.compile(r"/api/runs/([^/]+)/status")
_CANCEL_PATH = re.compile(r"/api/runs/([^/]+)/cancel")
_RUN_PATH = re.compile(r"/api/runs/([^/]+)")
_CONFIG_TYPE_BY_PATH = {"/api/runs": RunConfig, "/api/sweeps": SweepConfig}


def build_handler(
    registry: RunRegistry, initial_run_id: str | None, viewer_dir: Path = _VIEWER_DIR
) -> type[BaseHTTPRequestHandler]:
    """Builds the request handler class bound to a registry.

    Args:
        registry: Run registry.
        initial_run_id: Run to open first in the viewer, or None.
        viewer_dir: Directory of viewer files.

    Returns:
        The handler class.
    """

    class Handler(BaseHTTPRequestHandler):
        """Serves viewer files, run data, and the run API."""

        def log_message(self, *args: object) -> None:
            """Suppresses per-request logging."""

        def _send_file(self, path: Path | None) -> None:
            """Writes a file, or 404 when it is missing."""
            if path is None or not path.is_file():
                self.send_error(404)
                return
            body = path.read_bytes()
            self.send_response(200)
            self.send_header(
                "Content-Type",
                _CONTENT_TYPE_BY_EXTENSION.get(path.suffix, "application/octet-stream"),
            )
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, payload: object, status: int = 200) -> None:
            """Writes a JSON response."""
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict:
            """Parses the request body as JSON; an empty body is `{}`."""
            length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(length) if length else b"{}"
            return json.loads(raw_body or b"{}")

        def do_GET(self) -> None:  # noqa: N802 -- name required by BaseHTTPRequestHandler
            """Serves data files, API reads, design-system files, and viewer files."""
            path = self.path.split("?")[0]
            if path.startswith(_DATA_PREFIX):
                run_id, _, relative_path = path[len(_DATA_PREFIX) :].partition("/")
                if not relative_path:
                    self.send_error(404)
                    return
                self._send_file(resolve_run_file(registry, run_id, relative_path))
                return
            if path == "/api/initial-run":
                self._send_json({"run_id": initial_run_id})
                return
            if path == "/api/runs":
                self._send_json(registry.list_runs())
                return
            status_match = _STATUS_PATH.fullmatch(path)
            if status_match:
                try:
                    self._send_json(registry.status(status_match.group(1)))
                except KeyError:
                    self._send_json({"error": "not found"}, status=404)
                return
            if path.startswith(_DESIGN_SYSTEM_PREFIX):
                self._send_file(
                    resolve_within(_DESIGN_SYSTEM_DIR, path[len(_DESIGN_SYSTEM_PREFIX) :])
                )
                return
            self._send_file(resolve_within(viewer_dir, "/index.html" if path == "/" else path))

        def do_POST(self) -> None:  # noqa: N802 -- name required by BaseHTTPRequestHandler
            """Queues runs and sweeps, and cancels runs."""
            path = self.path.split("?")[0]
            if path in _CONFIG_TYPE_BY_PATH:
                try:
                    run_id = enqueue_request(
                        registry, self._read_json_body(), _CONFIG_TYPE_BY_PATH[path]
                    )
                except Exception as e:
                    self._send_json({"error": str(e)}, status=400)
                    return
                self._send_json({"run_id": run_id})
                return
            cancel_match = _CANCEL_PATH.fullmatch(path)
            if cancel_match:
                try:
                    registry.cancel(cancel_match.group(1))
                except KeyError:
                    self._send_json({"error": "not found"}, status=404)
                    return
                self._send_json({"ok": True})
                return
            self.send_error(404)

        def do_DELETE(self) -> None:  # noqa: N802 -- name required by BaseHTTPRequestHandler
            """Deletes a run."""
            run_match = _RUN_PATH.fullmatch(self.path.split("?")[0])
            if run_match:
                registry.delete(run_match.group(1))
                self._send_json({"ok": True})
                return
            self.send_error(404)

    return Handler


def serve(
    output_root: Path, initial_run_id: str | None = None, host: str = "127.0.0.1", port: int = 8801
) -> None:
    """Serves the viewer until interrupted.

    Args:
        output_root: Directory holding run subdirectories; created if absent.
        initial_run_id: Run to open first, or None.
        host: Bind address.
        port: Bind port.
    """
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(
        (host, port), build_handler(RunRegistry(output_root), initial_run_id)
    )
    print(f"parable viewer on http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
