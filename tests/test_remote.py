import threading

import pytest

from scpistudio.core.backend import LocalBackend
from scpistudio.core.transports import TransportError
from scpistudio.remote.client import RemoteBackend, RemoteError, SshTunnel
from scpistudio.remote.server import BackendServer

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
        # calls from another thread use their own connection
        result = {}
        t = threading.Thread(target=lambda: result.setdefault("n", len(remote.instruments())))
        t.start()
        t.join()
        assert result["n"] == 1
    finally:
        remote.close()


def test_token_is_required(server):
    with pytest.raises(RemoteError):
        RemoteBackend("127.0.0.1", server.port, token="wrong")


def test_ssh_command_line():
    tunnel = SshTunnel("me@lab", remote_port=7777, ssh_port=2222, remote_command="/opt/venv/bin/scpistudio")
    tunnel.local_port = 40000
    cmd = tunnel.command()
    assert cmd[0] == "ssh" and "-p" in cmd and "2222" in cmd
    assert "127.0.0.1:40000:127.0.0.1:7777" in cmd
    assert cmd[-2] == "me@lab"
    assert cmd[-1].startswith("/opt/venv/bin/scpistudio server --port 7777 --exit-on-eof")
    tunnel.start_server = False
    assert "-N" in tunnel.command()
