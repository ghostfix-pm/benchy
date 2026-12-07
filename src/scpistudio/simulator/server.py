"""Expose a simulated instrument on a TCP port.

Useful to try the real LAN/Telnet code path without hardware::

    scpistudio simserver --model DMM --port 5025
    scpistudio simserver --model PSU --port 5024 --prompt "SCPI> "
"""

from __future__ import annotations

import socketserver

from .models import create_sim


def make_server(model: str, host: str = "127.0.0.1", port: int = 5025, prompt: str = "") -> socketserver.ThreadingTCPServer:
    instrument = create_sim(model)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            if prompt:
                self.wfile.write(f"Welcome to {instrument.model} (simulated)\r\n{prompt}".encode())
            for raw in self.rfile:
                line = raw.decode("latin-1").strip()
                if not line:
                    continue
                if prompt:  # Telnet-style echo
                    self.wfile.write((line + "\r\n").encode())
                response = instrument.handle(line)
                if response is not None:
                    self.wfile.write((response + ("\r\n" if prompt else "\n")).encode())
                if prompt:
                    self.wfile.write(prompt.encode())

    socketserver.ThreadingTCPServer.allow_reuse_address = True
    server = socketserver.ThreadingTCPServer((host, port), Handler)
    server.daemon_threads = True
    return server
