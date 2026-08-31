"""
Local dev server for the parable review viewer. Pure stdlib (http.server),
mirroring paradigm's io/devserver.py — no web-framework dependency.

Unlike a plain static-file server, this one also runs a RunRegistry
(parable.jobs) so the viewer can list/generate/cancel/delete runs from the
browser, not just read ones already on disk. The exact same RunRegistry
class backs the hosted API (parable/parable/io/api.py) — this module is
just the stdlib-http.server transport for it, the way paradigm's
io/devserver.py and io/api.py both wrap the same io/service.py.

Serves:

    /                        the viewer app itself (parable/viewer/)
    /data/<run_id>/<path>    a run's artifacts (manifest.csv, run_meta.json,
                             cases/<id>/{case.json,metrics.json,
                             paradigm_result.json,*.stl}) — .csv/.json/.stl
                             only, anything else 404s
    /design-system/<path>    vendored design-system assets (absolute path —
                             see the module docstring history in git log
                             for why this isn't a relative link; used to be
                             /content-system/<path> pointing at a git
                             submodule, now a plain vendored directory)
    GET  /api/initial-run    {"run_id": ...} or {"run_id": null} — which run,
                             if any, to open as the first tab on load
    GET  /api/runs           list of all runs (finished-on-disk + in-flight)
    POST /api/runs           body = RunConfig -> enqueues a new plain run,
                             returns {"run_id": ...} immediately (never blocks)
    POST /api/sweeps         body = SweepConfig -> enqueues a new severity
                             sweep, same shape/semantics as POST /api/runs
    GET  /api/runs/<id>/status
    POST /api/runs/<id>/cancel
    DELETE /api/runs/<id>

Run (via the CLI, not this module directly):
    parable viewer                          # no initial run, output_root=runs/
    parable viewer --run runs/dev_run       # opens that run as the first tab
    parable viewer --config examples/basic_run.yaml
Then open http://localhost:8801/
"""

from __future__ import annotations

import json
import re
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from parable.config import RunConfig
from parable.jobs import RunRegistry
from parable.sweep_config import SweepConfig

# Static assets ship inside the package (declared as package-data in
# pyproject.toml), so `parable viewer` works from a wheel install and not just
# from an editable checkout — these used to resolve to the repo root, which
# doesn't exist once installed.
_VIEWER_DIR = Path(__file__).resolve().parent / "static"
_DESIGN_SYSTEM_DIR = _VIEWER_DIR / "design-system"

_CONTENT_TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".csv": "text/csv",
    ".svg": "image/svg+xml",
    ".stl": "application/octet-stream",
}

_DATA_ALLOWED_EXTS = {".csv", ".json", ".stl"}
_RUN_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")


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


def build_handler(registry: RunRegistry, initial_run_id: str | None, viewer_dir: Path = _VIEWER_DIR):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass  # quiet

        # ── response helpers ────────────────────────────────────────────
        def _send_file(self, path: Path) -> None:
            if not path.is_file():
                self.send_error(404)
                return
            ctype = _CONTENT_TYPES.get(path.suffix, "application/octet-stream")
            body = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, obj, code: int = 200) -> None:
            body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict:
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            return json.loads(raw or b"{}")

        # ── GET ──────────────────────────────────────────────────────────
        def do_GET(self):
            path = self.path.split("?")[0]

            if path.startswith("/data/"):
                self._handle_data_get(path[len("/data/"):])
                return

            if path == "/api/initial-run":
                self._send_json({"run_id": initial_run_id})
                return

            if path == "/api/runs":
                self._send_json(registry.list_runs())
                return

            m = re.fullmatch(r"/api/runs/([^/]+)/status", path)
            if m:
                try:
                    self._send_json(registry.status(m.group(1)))
                except KeyError:
                    self._send_json({"error": "not found"}, code=404)
                return

            if path.startswith("/design-system/"):
                rel = path[len("/design-system/"):]
                resolved = _resolve_within(_DESIGN_SYSTEM_DIR, rel)
                if resolved is None:
                    self.send_error(404)
                    return
                self._send_file(resolved)
                return

            if path == "/":
                path = "/index.html"
            resolved = _resolve_within(viewer_dir, path)
            if resolved is None:
                self.send_error(404)
                return
            self._send_file(resolved)

        def _handle_data_get(self, rel: str) -> None:
            parts = rel.split("/", 1)
            if len(parts) != 2 or not _RUN_ID_RE.match(parts[0]):
                self.send_error(404)
                return
            run_id, sub_rel = parts
            if Path(sub_rel).suffix not in _DATA_ALLOWED_EXTS:
                self.send_error(404)
                return
            run_dir = registry.output_root / run_id
            resolved = _resolve_within(run_dir, sub_rel)
            if resolved is None:
                self.send_error(404)
                return
            self._send_file(resolved)

        # ── POST ─────────────────────────────────────────────────────────
        def do_POST(self):
            path = self.path.split("?")[0]

            if path == "/api/runs":
                try:
                    body = self._read_json_body()
                    body = dict(body)
                    body.setdefault("run_id", _make_run_id())
                    if not _RUN_ID_RE.match(body["run_id"]):
                        self._send_json({"error": "run_id must contain only letters, digits, '.', '_', '-'"}, code=400)
                        return
                    body["output_root"] = str(registry.output_root)
                    cfg = RunConfig.model_validate(body)
                    run_id = registry.enqueue(cfg)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, code=400)
                    return
                except Exception as exc:
                    self._send_json({"error": str(exc)}, code=400)
                    return
                self._send_json({"run_id": run_id})
                return

            if path == "/api/sweeps":
                try:
                    body = self._read_json_body()
                    body = dict(body)
                    body.setdefault("run_id", _make_run_id())
                    if not _RUN_ID_RE.match(body["run_id"]):
                        self._send_json({"error": "run_id must contain only letters, digits, '.', '_', '-'"}, code=400)
                        return
                    body["output_root"] = str(registry.output_root)
                    cfg = SweepConfig.model_validate(body)
                    run_id = registry.enqueue(cfg)
                except ValueError as exc:
                    self._send_json({"error": str(exc)}, code=400)
                    return
                except Exception as exc:
                    self._send_json({"error": str(exc)}, code=400)
                    return
                self._send_json({"run_id": run_id})
                return

            m = re.fullmatch(r"/api/runs/([^/]+)/cancel", path)
            if m:
                try:
                    registry.cancel(m.group(1))
                except KeyError:
                    self._send_json({"error": "not found"}, code=404)
                    return
                self._send_json({"ok": True})
                return

            self.send_error(404)

        # ── DELETE ───────────────────────────────────────────────────────
        def do_DELETE(self):
            path = self.path.split("?")[0]
            m = re.fullmatch(r"/api/runs/([^/]+)", path)
            if m:
                registry.delete(m.group(1))
                self._send_json({"ok": True})
                return
            self.send_error(404)

    return Handler


def serve(output_root: Path, initial_run_id: str | None = None,
          host: str = "127.0.0.1", port: int = 8801) -> None:
    output_root = Path(output_root)
    output_root.mkdir(parents=True, exist_ok=True)

    registry = RunRegistry(output_root)
    handler = build_handler(registry, initial_run_id)
    srv = ThreadingHTTPServer((host, port), handler)
    print(f"parable viewer on http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
