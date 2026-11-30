"""Lightweight local HTTP bridge (`127.0.0.1:18765`) connecting the native Rust `jarvis-notch.exe`
to the Python JARVIS AI brain & optional Dashboard overlay.

Zero external dependencies (Python stdlib `http.server` only).
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable

log = logging.getLogger("jarvis.notch_api")


class NotchLocalBridgeServer:
    """Loopback-only HTTP server for Rust <-> Python JARVIS communication."""

    def __init__(
        self,
        *,
        on_toggle_dashboard: Callable[[], None] | None = None,
        on_status: Callable[[], dict[str, Any]] | None = None,
        host: str = "127.0.0.1",
        port: int = 18765,
    ) -> None:
        self._host = host
        self._port = port
        self._on_toggle_dashboard = on_toggle_dashboard
        self._on_status = on_status
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> bool:
        if self._server is not None:
            return True
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                return

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                if self.path == "/health":
                    self._send_json(200, {"ok": True})
                elif self.path == "/status":
                    data = parent._on_status() if parent._on_status else {"ok": True}
                    self._send_json(200, data)
                else:
                    self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                if self.path == "/toggle-dashboard":
                    if parent._on_toggle_dashboard:
                        parent._on_toggle_dashboard()
                    self._send_json(200, {"ok": True})
                else:
                    self._send_json(404, {"error": "not_found"})

        try:
            self._server = ThreadingHTTPServer((self._host, self._port), _Handler)
            self._thread = threading.Thread(
                target=self._server.serve_forever,
                name="jarvis-notch-bridge",
                daemon=True,
            )
            self._thread.start()
            log.info("Notch local bridge listening on http://%s:%d", self._host, self._port)
            return True
        except Exception as exc:
            log.debug("Notch local bridge could not bind: %s", exc)
            self._server = None
            return False

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.shutdown()
                self._server.server_close()
            except Exception:
                pass
            self._server = None
