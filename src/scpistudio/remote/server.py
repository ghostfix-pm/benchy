"""Server mode: serve a LocalBackend to remote GUIs.

The server listens on 127.0.0.1 by default, so it is only reachable through an
SSH tunnel (``scpistudio client user@host`` sets that up automatically).
"""

from __future__ import annotations

import hmac
import logging
import socketserver
import sys
import threading

from scpistudio.core.backend import Backend, LocalBackend

from . import protocol

log = logging.getLogger(__name__)

ALLOWED_METHODS = frozenset(Backend.__abstractmethods__)


class BackendServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, backend: LocalBackend, host: str = "127.0.0.1",
                 port: int = protocol.DEFAULT_PORT, token: str | None = None) -> None:
        self.backend = backend
        self.token = token or None
        super().__init__((host, port), _Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]


class _Handler(socketserver.StreamRequestHandler):
    server: BackendServer

    def handle(self) -> None:
        peer = "%s:%s" % self.client_address[:2]
        log.info("Client connected from %s", peer)
        authed = self.server.token is None
        while True:
            try:
                msg = protocol.receive(self.rfile)
            except (OSError, ValueError):
                break
            if msg is None:
                break
            req_id, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or []
            try:
                if method == "hello":
                    token = params[0] if params else None
                    if self.server.token and not hmac.compare_digest(str(token or ""), self.server.token):
                        raise PermissionError("Invalid token")
                    authed = True
                    result = {"protocol": protocol.PROTOCOL_VERSION, **self.server.backend.info(), "mode": "remote"}
                elif not authed:
                    raise PermissionError("Authentication required")
                elif method in ALLOWED_METHODS:
                    result = getattr(self.server.backend, method)(*params)
                else:
                    raise AttributeError(f"Unknown method '{method}'")
                reply = {"id": req_id, "result": result}
            except Exception as exc:  # noqa: BLE001 - errors are sent to the client
                reply = {"id": req_id, "error": {"type": type(exc).__name__, "message": str(exc)}}
            try:
                protocol.send(self.wfile, reply)
            except OSError:
                break
        log.info("Client %s disconnected", peer)


def run_server(host: str, port: int, demo: bool = False, workspace: dict | None = None,
               token: str | None = None, exit_on_stdin_eof: bool = False) -> None:
    backend = LocalBackend()
    if workspace:
        backend.import_workspace(workspace)
    if demo:
        backend.load_demo()
    server = BackendServer(backend, host, port, token)
    print(f"SCPI Studio server listening on {host}:{server.port}  (Ctrl+C to stop)", flush=True)
    if exit_on_stdin_eof:
        # Started by `scpistudio client` through ssh: quit when the ssh session ends.
        def watch() -> None:
            sys.stdin.read()
            server.shutdown()

        threading.Thread(target=watch, daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        backend.close()
        print("Server stopped", flush=True)
