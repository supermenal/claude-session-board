"""Local web server for the board. Listens on 127.0.0.1 only.

Guards: the Host header must be ours (blocks DNS-rebinding reads) and every
action needs a custom header plus a JSON body (blocks other web pages from
triggering actions, since browsers cannot send those cross-site without a
preflight this server never approves).
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from board import actions, projects, snapshot, store  # noqa: E402

PORT = int(os.environ.get("SESSION_BOARD_PORT", "47123"))
ALLOWED_HOSTS = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
MAX_BODY = 50_000
NO_REFRESH = {"go", "new_tab"}  # these change nothing on the board
STATIC_FILES = {"style.css", "app.js", "views.js", "header.js", "usage.js", "search.js", "notify.js", "dnd.js", "icons.js"}
STATIC_TYPES = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8",
                "js": "text/javascript; charset=utf-8"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code, body, content_type="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _static(self, name):
        with open(os.path.join(STATIC_DIR, name), "rb") as fh:
            return self._send(200, fh.read(), STATIC_TYPES[name.rsplit(".", 1)[1]])

    def _host_ok(self):
        if self.headers.get("Host") in ALLOWED_HOSTS:
            return True
        self._send(403, {"error": "forbidden host"})
        return False

    def do_GET(self):
        if not self._host_ok():
            return
        path = urlsplit(self.path).path
        if path == "/api/state":
            return self._send(200, snapshot.latest())
        if path in ("/", "/index.html"):
            return self._static("index.html")
        if path.lstrip("/") in STATIC_FILES:
            return self._static(path.lstrip("/"))
        self._send(404, {"error": "not found"})

    def do_POST(self):
        if not self._host_ok():
            return
        if self.headers.get("X-Board") != "1" or "application/json" not in (
            self.headers.get("Content-Type") or ""
        ):
            return self._send(403, {"error": "missing board header"})
        name = urlsplit(self.path).path.removeprefix("/api/")
        handler = actions.ACTIONS.get(name)
        if not handler:
            return self._send(404, {"error": "unknown action"})
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._send(413, {"error": "too large"})
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise actions.ActionError("Bad request")
            message = handler(body)
            if name not in NO_REFRESH:
                snapshot.refresh_now()
            return self._send(200, {"ok": True, "message": message})
        except actions.ActionError as exc:
            return self._send(400, {"ok": False, "message": str(exc)})
        except Exception as exc:
            store.log(f"action {name} failed: {exc!r}")
            return self._send(500, {"ok": False, "message": f"Failed: {exc}"})


def main():
    projects.start_worker()
    snapshot.start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    store.log(f"board listening on 127.0.0.1:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
