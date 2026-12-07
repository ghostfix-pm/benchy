"""Command line entry point.

    scpistudio                      start the GUI
    scpistudio --demo               GUI with simulated instruments
    scpistudio server               headless server (use it through SSH)
    scpistudio client user@host     GUI driving a remote server over SSH
    scpistudio simserver            simulated instrument on a TCP port
    scpistudio ports                list serial ports
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from scpistudio import __version__
from scpistudio.remote.protocol import DEFAULT_PORT


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="scpistudio", description="Monitor and control SCPI instruments.")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    p.add_argument("-v", "--verbose", action="store_true", help="debug logging")
    p.add_argument("--demo", action="store_true", help="start with simulated instruments")
    p.add_argument("--workspace", metavar="FILE", help="open a workspace file")
    sub = p.add_subparsers(dest="command")

    g = sub.add_parser("gui", help="start the graphical interface (default)")
    g.add_argument("--demo", action="store_true", help="start with simulated instruments")
    g.add_argument("--workspace", metavar="FILE", help="open a workspace file")

    s = sub.add_parser("server", help="run headless; GUIs connect with 'scpistudio client'")
    s.add_argument("--host", default="127.0.0.1",
                   help="listen address (default 127.0.0.1 = reachable only through SSH)")
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    s.add_argument("--token", help="require this shared secret from clients")
    s.add_argument("--demo", action="store_true", help="load the demo instruments")
    s.add_argument("--workspace", metavar="FILE", help="load a workspace file")
    s.add_argument("--exit-on-eof", action="store_true", help=argparse.SUPPRESS)

    c = sub.add_parser("client", help="GUI connected to a remote server")
    c.add_argument("target", nargs="?", default="", help="SSH target user@host (omit with --direct)")
    c.add_argument("--port", type=int, default=DEFAULT_PORT, help="server port on the remote side")
    c.add_argument("--ssh-port", type=int, default=22)
    c.add_argument("--no-start-server", action="store_true",
                   help="the server is already running remotely; only open the tunnel")
    c.add_argument("--remote-command", default="scpistudio", help="how to run scpistudio on the remote host")
    c.add_argument("--server-args", default="", help="extra args for the remote server, e.g. '--demo'")
    c.add_argument("--direct", metavar="HOST", help="connect without SSH to HOST:--port")
    c.add_argument("--token")

    ss = sub.add_parser("simserver", help="serve a simulated instrument over TCP")
    ss.add_argument("--model", default="PSU", help="PSU, DMM, SIGGEN, SCOPE or SA")
    ss.add_argument("--host", default="127.0.0.1")
    ss.add_argument("--port", type=int, default=5025)
    ss.add_argument("--prompt", default="", help="Telnet style prompt, e.g. 'SCPI> '")

    sub.add_parser("ports", help="list serial ports")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    cmd = args.command or "gui"

    if cmd == "gui":
        from scpistudio.gui.app import run_gui

        return run_gui(demo=args.demo, workspace=args.workspace)

    if cmd == "server":
        from scpistudio.remote.server import run_server

        workspace = None
        if args.workspace:
            with open(args.workspace, encoding="utf-8") as fh:
                workspace = json.load(fh)
        run_server(args.host, args.port, demo=args.demo, workspace=workspace,
                   token=args.token, exit_on_stdin_eof=args.exit_on_eof)
        return 0

    if cmd == "client":
        from scpistudio.gui.app import run_gui
        from scpistudio.remote.client import connect_remote

        if not args.target and not args.direct:
            print("Give an SSH target (user@host) or --direct HOST", file=sys.stderr)
            return 2
        where = args.target or f"{args.direct}:{args.port}"
        print(f"Connecting to {where} …", flush=True)
        try:
            backend = connect_remote(target=args.target, host=args.direct or "127.0.0.1", port=args.port,
                                     ssh_port=args.ssh_port, start_server=not args.no_start_server,
                                     remote_command=args.remote_command, server_args=args.server_args,
                                     token=args.token)
        except Exception as exc:  # noqa: BLE001
            print(f"Connection failed: {exc}", file=sys.stderr)
            return 1
        return run_gui(remote=backend)

    if cmd == "simserver":
        from scpistudio.simulator.server import make_server

        server = make_server(args.model, args.host, args.port, args.prompt)
        print(f"Simulated {args.model} on {args.host}:{args.port} (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0

    if cmd == "ports":
        from serial.tools import list_ports

        ports = sorted(list_ports.comports(), key=lambda p: p.device)
        for port in ports:
            print(f"{port.device:20s} {port.description}")
        if not ports:
            print("No serial ports found")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
