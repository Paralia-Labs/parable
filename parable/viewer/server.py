"""
Minimal local dev server for the parable review viewer. Pure stdlib
(http.server), mirroring paradigm's io/devserver.py — no web-framework
dependency, since this is a debugging/review tool, not a production backend.

Unlike paradigm's viewer, parable's review viewer has no live-compute step to
expose: it only ever reads already-computed artifacts from a prior `parable
run`. So this server serves three static trees:

    /                    the viewer app itself (parable/viewer/, sibling to
                         the `parable` package — requires a source/editable
                         install, same limitation paradigm's devserver
                         already has)
    /data/<path>         the run directory (manifest.csv, run_meta.json,
                         cases/<id>/{case.json,metrics.json,paradigm_result.json,
                         clean_mesh.stl,perturbed_mesh.stl}) — restricted to
                         .csv/.json/.stl, anything else 404s
    /content-system/<path>  the content-system submodule (06_Code/content-system,
                         sibling of `paralia/`) — the viewer's <link>/<script>
                         tags reference this as an absolute URL path rather
                         than a `../../../` relative one, since a relative
                         path is resolved against the *served URL*, not the
                         file's location on disk, once it's going through an
                         HTTP server instead of being opened via file://

Run (via the CLI, not this module directly):
    parable viewer --run runs/dev_run
    parable viewer --config examples/basic_run.yaml
Then open http://localhost:8801/
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_VIEWER_DIR = Path(__file__).resolve().parents[2] / "viewer"
_CONTENT_SYSTEM_DIR = _VIEWER_DIR.parents[2] / "content-system"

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


def _resolve_within(root: Path, rel_path: str) -> Path | None:
    """Resolve rel_path under root, refusing anything that escapes it."""
    candidate = (root / rel_path.lstrip("/")).resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError:
        return None
    return candidate


def build_handler(run_dir: Path, viewer_dir: Path = _VIEWER_DIR):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass  # quiet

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

        def do_GET(self):
            path = self.path.split("?")[0]

            if path.startswith("/data/"):
                rel = path[len("/data/"):]
                if Path(rel).suffix not in _DATA_ALLOWED_EXTS:
                    self.send_error(404)
                    return
                resolved = _resolve_within(run_dir, rel)
                if resolved is None:
                    self.send_error(404)
                    return
                self._send_file(resolved)
                return

            if path.startswith("/content-system/"):
                rel = path[len("/content-system/"):]
                resolved = _resolve_within(_CONTENT_SYSTEM_DIR, rel)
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

    return Handler


def serve(run_dir: Path, host: str = "127.0.0.1", port: int = 8801) -> None:
    run_dir = Path(run_dir)
    manifest = run_dir / "manifest.csv"
    if not manifest.is_file():
        raise SystemExit(
            f"no manifest.csv found in {run_dir} — run `parable run --config <path>` first"
        )

    handler = build_handler(run_dir)
    srv = ThreadingHTTPServer((host, port), handler)
    print(f"parable viewer on http://{host}:{port}/  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
