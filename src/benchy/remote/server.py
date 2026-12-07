"""Server mode: serve a LocalBackend to remote GUIs.

The server listens on 127.0.0.1 by default, so it is only reachable through an
SSH tunnel (``benchy client user@host`` sets that up automatically). It runs
either headless (``benchy server``) or inside a GUI (Remote -> Share this
computer), see ``start_background_server``.
"""

from __future__ import annotations

import hmac
import logging
import socket
import socketserver
import sys
import threading

from benchy.core.backend import Backend, LocalBackend

from . import protocol

log = logging.getLogger(__name__)

ALLOWED_METHODS = frozenset(Backend.__abstractmethods__)


class BackendServer(socketserver.ThreadingTCPServer):
    # On Windows SO_REUSEADDR lets a second server take over a port in use;
    # there we ask for the port exclusively instead (see server_bind).
    allow_reuse_address = sys.platform != "win32"
    daemon_threads = True

    def __init__(self, backend: LocalBackend, host: str = "127.0.0.1",
                 port: int = protocol.DEFAULT_PORT, token: str | None = None) -> None:
        self.backend = backend
        self.token = token or None
        super().__init__((host, port), _Handler)

    def server_bind(self) -> None:
        if sys.platform == "win32" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()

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


def benchy_answers(port: int, host: str = "127.0.0.1", timeout: float = 3.0) -> bool:
    """True when a Benchy server (any token) answers on host:port."""
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            stream = sock.makefile("rwb")
            protocol.send(stream, {"id": 0, "method": "hello", "params": []})
            reply = protocol.receive(stream)
    except (OSError, ValueError):
        return False
    return isinstance(reply, dict) and reply.get("id") == 0


def start_background_server(backend: LocalBackend, host: str = "127.0.0.1",
                            port: int = protocol.DEFAULT_PORT,
                            token: str | None = None) -> BackendServer:
    """Serve ``backend`` from a daemon thread; stop it with ``stop_background_server``."""
    server = BackendServer(backend, host, port, token)
    threading.Thread(target=server.serve_forever, name="benchy-server", daemon=True).start()
    log.info("Sharing on %s:%s", host, server.port)
    return server


def stop_background_server(server: BackendServer) -> None:
    server.shutdown()
    server.server_close()
    log.info("Stopped sharing")


def run_server(host: str, port: int, demo: bool = False, workspace: dict | None = None,
               token: str | None = None, exit_on_stdin_eof: bool = False) -> None:
    backend = LocalBackend()
    try:
        server = BackendServer(backend, host, port, token)
    except OSError as exc:
        backend.close()
        if exit_on_stdin_eof and benchy_answers(port):
            # Started by `benchy client`, and a Benchy (e.g. a GUI sharing this
            # computer) already serves the port: the ssh tunnel reaches it.
            print(f"Using the Benchy already running on port {port}", flush=True)
            sys.stdin.read()
            return
        raise SystemExit(f"Cannot listen on {host}:{port}: {exc}\n"
                         "Is another Benchy already sharing this computer?") from exc
    if workspace:
        backend.import_workspace(workspace)
    if demo:
        backend.load_demo()
    print(f"Benchy server listening on {host}:{server.port}  (Ctrl+C to stop)", flush=True)
    if exit_on_stdin_eof:
        # Started by `benchy client` through ssh: quit when the ssh session ends.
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
