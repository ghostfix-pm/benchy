"""Client mode: a Backend that forwards every call to a remote server.

``SshTunnel`` starts ``ssh -L ...`` (OpenSSH ships with Linux, macOS and
Windows 10+), optionally launching the server on the remote host, so the user
only needs SSH access to the lab computer.
"""

from __future__ import annotations

import shlex
import socket
import subprocess
import threading
import time
from typing import Any

from scpistudio.core.backend import Backend, BackendError
from scpistudio.core.transports import TransportError

from . import protocol

_TRANSPORT_ERRORS = {"TransportError", "TransportTimeout", "TransportClosed", "NotConnectedError"}


class RemoteError(BackendError):
    pass


class RemoteBackend(Backend):
    """Each thread gets its own socket so slow calls never block polling."""

    def __init__(self, host: str = "127.0.0.1", port: int = protocol.DEFAULT_PORT,
                 token: str | None = None, tunnel: "SshTunnel | None" = None, label: str = "") -> None:
        self.host, self.port, self.token, self.tunnel = host, port, token, tunnel
        self.label = label or f"{host}:{port}"
        self._local = threading.local()
        self._sockets: list[socket.socket] = []
        self._ids = 0
        self._lock = threading.Lock()
        self._info = self._connection()[2]

    # ---- plumbing ---------------------------------------------------------
    def _connection(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            try:
                sock = socket.create_connection((self.host, self.port), timeout=30)
            except OSError as exc:
                raise RemoteError(f"Cannot reach server {self.host}:{self.port}: {exc}") from exc
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            stream = sock.makefile("rwb")
            with self._lock:
                self._sockets.append(sock)
            info = self._roundtrip(stream, "hello", [self.token])
            conn = (sock, stream, info)
            self._local.conn = conn
        return conn

    def _roundtrip(self, stream, method: str, params: list) -> Any:
        with self._lock:
            self._ids += 1
            req_id = self._ids
        try:
            protocol.send(stream, {"id": req_id, "method": method, "params": params})
            reply = protocol.receive(stream)
        except (OSError, ValueError) as exc:
            self._local.conn = None
            raise RemoteError(f"Lost connection to server: {exc}") from exc
        if reply is None:
            self._local.conn = None
            raise RemoteError("Server closed the connection")
        if "error" in reply:
            err = reply["error"]
            cls = TransportError if err.get("type") in _TRANSPORT_ERRORS else RemoteError
            raise cls(err.get("message", "Remote error"))
        return reply.get("result")

    def _call(self, method: str, *params: Any) -> Any:
        _, stream, _ = self._connection()
        return self._roundtrip(stream, method, list(params))

    # ---- Backend API --------------------------------------------------------
    def info(self) -> dict:
        return {**self._info, "mode": "remote", "label": self.label}

    def transports(self): return self._call("transports")
    def test_connection(self, transport, params): return self._call("test_connection", transport, params)
    def instruments(self): return self._call("instruments")
    def add_instrument(self, config): return self._call("add_instrument", config)
    def update_instrument(self, config): return self._call("update_instrument", config)
    def remove_instrument(self, instrument_id): return self._call("remove_instrument", instrument_id)
    def connect(self, instrument_id): return self._call("connect", instrument_id)
    def disconnect(self, instrument_id): return self._call("disconnect", instrument_id)
    def write(self, instrument_id, command): return self._call("write", instrument_id, command)
    def query(self, instrument_id, command): return self._call("query", instrument_id, command)
    def measure_link(self, instrument_id, command): return self._call("measure_link", instrument_id, command)
    def monitors(self): return self._call("monitors")
    def add_monitor(self, config): return self._call("add_monitor", config)
    def update_monitor(self, config): return self._call("update_monitor", config)
    def remove_monitor(self, monitor_id): return self._call("remove_monitor", monitor_id)
    def start_monitor(self, monitor_id): return self._call("start_monitor", monitor_id)
    def stop_monitor(self, monitor_id): return self._call("stop_monitor", monitor_id)
    def start_all(self): return self._call("start_all")
    def stop_all(self): return self._call("stop_all")
    def reset_monitor(self, monitor_id): return self._call("reset_monitor", monitor_id)
    def poll(self, cursors): return self._call("poll", cursors)
    def export_workspace(self): return self._call("export_workspace")
    def import_workspace(self, data): return self._call("import_workspace", data)
    def load_demo(self): return self._call("load_demo")

    def close(self) -> None:
        with self._lock:
            for sock in self._sockets:
                try:
                    sock.close()
                except OSError:
                    pass
            self._sockets.clear()
        self._local = threading.local()
        if self.tunnel:
            self.tunnel.close()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class SshTunnel:
    """``ssh -L local:127.0.0.1:remote target [scpistudio server ...]``."""

    def __init__(self, target: str, remote_port: int = protocol.DEFAULT_PORT, ssh_port: int = 22,
                 start_server: bool = True, remote_command: str = "scpistudio",
                 server_args: str = "", identity: str = "") -> None:
        self.target = target
        self.remote_port = remote_port
        self.ssh_port = ssh_port
        self.start_server = start_server
        self.remote_command = remote_command
        self.server_args = server_args
        self.identity = identity
        self.local_port = 0
        self._proc: subprocess.Popen | None = None

    def command(self) -> list[str]:
        cmd = ["ssh", "-p", str(self.ssh_port), "-o", "ExitOnForwardFailure=yes",
               "-o", "ServerAliveInterval=15",
               "-L", f"127.0.0.1:{self.local_port}:127.0.0.1:{self.remote_port}"]
        if self.identity:
            cmd += ["-i", self.identity]
        if self.start_server:
            remote = f"{self.remote_command} server --port {self.remote_port} --exit-on-eof {self.server_args}"
            cmd += [self.target, remote.strip()]
        else:
            cmd += ["-N", self.target]
        return cmd

    def start(self, timeout: float = 30.0) -> int:
        self.local_port = _free_port()
        self._proc = subprocess.Popen(self.command(), stdin=subprocess.PIPE,
                                      stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._proc.poll() is not None:
                err = self._proc.stderr.read().decode(errors="replace").strip() if self._proc.stderr else ""
                raise RemoteError(f"ssh exited with code {self._proc.returncode}: {err or 'see terminal'}\n"
                                  f"Command: {shlex.join(self.command())}")
            if self._server_answers():
                return self.local_port
            time.sleep(0.3)
        self.close()
        raise RemoteError(f"Timed out waiting for the server through ssh ({timeout:.0f} s)")

    def _server_answers(self) -> bool:
        """True once a hello round-trip works through the tunnel."""
        try:
            with socket.create_connection(("127.0.0.1", self.local_port), timeout=2) as sock:
                stream = sock.makefile("rwb")
                protocol.send(stream, {"id": 0, "method": "hello", "params": []})
                return protocol.receive(stream) is not None
        except (OSError, ValueError):
            return False

    def close(self) -> None:
        if self._proc and self._proc.poll() is None:
            try:
                if self._proc.stdin:
                    self._proc.stdin.close()  # remote server exits on EOF
                self._proc.wait(timeout=3)
            except (OSError, subprocess.TimeoutExpired):
                self._proc.terminate()
        self._proc = None


def connect_remote(target: str = "", host: str = "127.0.0.1", port: int = protocol.DEFAULT_PORT,
                   ssh_port: int = 22, start_server: bool = True, remote_command: str = "scpistudio",
                   server_args: str = "", token: str | None = None) -> RemoteBackend:
    """Connect via SSH when ``target`` (``user@host``) is given, else directly to host:port."""
    if target:
        tunnel = SshTunnel(target, port, ssh_port, start_server, remote_command, server_args)
        local_port = tunnel.start()
        try:
            return RemoteBackend("127.0.0.1", local_port, token, tunnel, label=f"{target} (ssh)")
        except Exception:
            tunnel.close()
            raise
    return RemoteBackend(host, port, token, label=f"{host}:{port}")
