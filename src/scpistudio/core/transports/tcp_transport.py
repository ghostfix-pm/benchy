"""LAN transports: raw SCPI socket (port 5025) and Telnet."""

from __future__ import annotations

import socket
import time
from collections import deque

from .base import Param, Transport, TransportClosed, TransportError
from .registry import register_transport

# Telnet protocol bytes
IAC, DONT, DO, WONT, WILL, SB, SE = 255, 254, 253, 252, 251, 250, 240
OPT_ECHO, OPT_SGA = 1, 3


@register_transport
class SocketTransport(Transport):
    name = "tcp"
    label = "TCP/IP socket (LAN)"
    description = "Raw SCPI over TCP, usually port 5025."
    order = 30
    default_port = 5025

    @classmethod
    def specific_parameters(cls) -> list[Param]:
        return [
            Param("host", "Host / IP", "str", "192.168.1.100"),
            Param("port", "Port", "int", cls.default_port, minimum=1, maximum=65535),
        ]

    @classmethod
    def summary(cls, params) -> str:
        return f"{params.get('host', '?')}:{params.get('port', cls.default_port)}"

    def _open_impl(self) -> None:
        host, port = self.params["host"], self.params["port"]
        try:
            self._sock = socket.create_connection((host, port), timeout=self.timeout)
        except OSError as exc:
            raise TransportError(f"Cannot connect to {host}:{port}: {exc}") from exc
        self._sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def _close_impl(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass

    def _send(self, data: bytes) -> None:
        try:
            self._sock.sendall(data)
        except OSError as exc:
            raise TransportClosed(f"Connection lost: {exc}") from exc

    def _recv(self, timeout: float) -> bytes:
        try:
            self._sock.settimeout(timeout if timeout > 0 else 0.0)
            data = self._sock.recv(4096)
        except (socket.timeout, BlockingIOError):
            return b""
        except OSError as exc:
            raise TransportClosed(f"Connection lost: {exc}") from exc
        if not data:
            raise TransportClosed("Connection closed by the instrument")
        return data


@register_transport
class TelnetTransport(SocketTransport):
    name = "telnet"
    label = "Telnet"
    description = "Telnet session; handles option negotiation, echo and prompts (e.g. 'SCPI> ')."
    order = 20
    default_port = 23

    @classmethod
    def specific_parameters(cls) -> list[Param]:
        return [
            *super().specific_parameters(),
            Param("prompt", "Prompt", "str", "", help="Text the instrument prints before each command, e.g. 'SCPI> '"),
            Param("strip_echo", "Ignore echoed commands", "bool", True),
        ]

    def __init__(self, **params) -> None:
        super().__init__(**params)
        self._pending = bytearray()
        self._echoes: deque[str] = deque(maxlen=32)  # sent commands whose echo may still arrive

    def _open_impl(self) -> None:
        super()._open_impl()
        # Let the banner / negotiation arrive, then discard it.
        time.sleep(0.2)
        while super()._recv(0.05):
            pass

    def _recv(self, timeout: float) -> bytes:
        return self._filter_iac(super()._recv(timeout))

    def _filter_iac(self, raw: bytes) -> bytes:
        """Strip telnet commands, refusing every option except ECHO/SGA."""
        buf = self._pending + raw
        self._pending = bytearray()
        out, reply, i = bytearray(), bytearray(), 0
        while i < len(buf):
            b = buf[i]
            if b != IAC:
                out.append(b)
                i += 1
                continue
            if i + 1 >= len(buf):
                self._pending = buf[i:]
                break
            cmd = buf[i + 1]
            if cmd == IAC:
                out.append(IAC)
                i += 2
            elif cmd in (DO, DONT, WILL, WONT):
                if i + 2 >= len(buf):
                    self._pending = buf[i:]
                    break
                opt = buf[i + 2]
                if cmd == DO:
                    reply += bytes([IAC, WONT, opt])
                elif cmd == WILL:
                    reply += bytes([IAC, DO if opt in (OPT_ECHO, OPT_SGA) else DONT, opt])
                i += 3
            elif cmd == SB:
                end = buf.find(bytes([IAC, SE]), i + 2)
                if end < 0:
                    self._pending = buf[i:]
                    break
                i = end + 2
            else:
                i += 2
        if reply:
            try:
                self._sock.sendall(bytes(reply))
            except OSError:
                pass
        return bytes(out)

    def write(self, command: str) -> None:
        if self.params["strip_echo"]:
            self._echoes.append(command.strip())
        super().write(command)

    def read_line(self, timeout: float | None = None) -> str:
        timeout = self.timeout if timeout is None else timeout
        deadline = time.monotonic() + timeout
        prompt = self.params["prompt"].strip()
        while True:
            line = super().read_line(max(0.0, deadline - time.monotonic()))
            if prompt:
                while line.startswith(prompt):
                    line = line[len(prompt):].strip()
            if not line:
                continue
            if line in self._echoes:
                self._echoes.remove(line)
                continue
            return line
