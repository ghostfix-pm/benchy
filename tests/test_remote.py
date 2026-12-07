import socket
import threading

import pytest

from benchy.core.backend import LocalBackend
from benchy.core.transports import TransportError
from benchy.remote.client import RemoteBackend, RemoteError, SshTunnel
from benchy.remote.server import BackendServer

from .conftest import wait_for


@pytest.fixture
def server():
    local = LocalBackend()
    srv = BackendServer(local, "127.0.0.1", 0, token="s3cret")
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv
    srv.shutdown()
    srv.server_close()
    local.close()


def test_remote_backend_full_flow(server):
    remote = RemoteBackend("127.0.0.1", server.port, token="s3cret")
    try:
        assert remote.info()["mode"] == "remote"
        assert any(t["name"] == "serial" for t in remote.transports())
        inst = remote.add_instrument({"name": "DMM", "transport": "sim", "params": {"model": "DMM"}})
        remote.connect(inst["id"])
        assert "SIM-DMM" in remote.query(inst["id"], "*IDN?")
        mon = remote.add_monitor({"instrument_id": inst["id"], "query": "MEAS:VOLT:DC?", "rate_hz": 50})
        remote.start_monitor(mon["id"])
        assert wait_for(lambda: remote.poll({mon["id"]: [-1, 0]})["monitors"][mon["id"]]["index"] > 5)
        # errors keep their category across the wire
        remote.disconnect(inst["id"])
        with pytest.raises(TransportError):
            remote.query(inst["id"], "*IDN?")
        with pytest.raises(RemoteError):
            remote.remove_monitor("does-not-exist")
        # calls from another thread work too
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("n", len(remote.instruments())))
        t.start()
        t.join()
        assert result["n"] == 1
    finally:
        remote.close()


def test_connections_are_reused_across_threads(server):
    remote = RemoteBackend("127.0.0.1", server.port, token="s3cret")
    try:
        # Many short-lived threads, one after another, like an idle thread pool
        # that retires and replaces its workers: still a single connection.
        for _ in range(20):
            t = threading.Thread(target=remote.instruments)
            t.start()
            t.join()
        assert len(remote._conns) == 1

        # Concurrent calls open extra connections, which are kept for reuse.
        barrier = threading.Barrier(4)
        def busy():
            barrier.wait()
            for _ in range(10):
                remote.instruments()
        threads = [threading.Thread(target=busy) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        n = len(remote._conns)
        assert 1 <= n <= 4
        assert len(remote._idle) == n
        for _ in range(10):
            remote.instruments()
        assert len(remote._conns) == n

        # A server error does not drop the connection; a broken one is replaced.
        with pytest.raises(RemoteError):
            remote.remove_monitor("does-not-exist")
        assert len(remote._conns) == n
        for sock, _ in remote._idle:
            sock.shutdown(socket.SHUT_RDWR)
        with pytest.raises(RemoteError):
            remote.instruments()
        assert remote.instruments() == []
    finally:
        remote.close()
    assert not remote._conns
    with pytest.raises(RemoteError):
        remote.instruments()


def test_token_is_required(server):
    with pytest.raises(RemoteError):
        RemoteBackend("127.0.0.1", server.port, token="wrong")


def test_ssh_command_line():
    tunnel = SshTunnel("me@lab", remote_port=7777, ssh_port=2222, remote_command="/opt/venv/bin/benchy")
    tunnel.local_port = 40000
    cmd = tunnel.command()
    assert cmd[0] == "ssh" and "-p" in cmd and "2222" in cmd
    assert "127.0.0.1:40000:127.0.0.1:7777" in cmd
    assert cmd[-2] == "me@lab"
    assert cmd[-1].startswith("/opt/venv/bin/benchy server --port 7777 --exit-on-eof")
    tunnel.start_server = False
    assert "-N" in tunnel.command()


def test_background_server_and_reuse(backend, monkeypatch, capsys):
    import io

    from benchy.remote.server import (
        benchy_answers,
        run_server,
        start_background_server,
        stop_background_server,
    )

    srv = start_background_server(backend, "127.0.0.1", 0, token="t")
    try:
        assert benchy_answers(srv.port)  # answers even without the token
        remote = RemoteBackend("127.0.0.1", srv.port, token="t")
        try:
            remote.add_instrument({"name": "DMM", "transport": "sim", "params": {"model": "DMM"}})
            assert [i["name"] for i in backend.instruments()] == ["DMM"]
        finally:
            remote.close()

        # Started by `benchy client` while the port is taken: reuse, don't fail.
        monkeypatch.setattr("sys.stdin", io.StringIO(""))
        run_server("127.0.0.1", srv.port, exit_on_stdin_eof=True)
        assert "already running" in capsys.readouterr().out
        # Started by hand: a clear error.
        with pytest.raises(SystemExit, match="Cannot listen"):
            run_server("127.0.0.1", srv.port)
    finally:
        stop_background_server(srv)
    assert not benchy_answers(srv.port, timeout=0.5)
