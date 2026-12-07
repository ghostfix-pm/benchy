import threading

import pytest

from scpistudio.core.transports import (
    TransportError,
    TransportTimeout,
    create_transport,
    get_transport_class,
    transport_classes,
)
from scpistudio.simulator.server import make_server


def test_registry_lists_builtin_transports():
    names = [cls.name for cls in transport_classes()]
    for expected in ("serial", "telnet", "tcp", "sim"):
        assert expected in names
    desc = get_transport_class("tcp").describe()
    assert {p["name"] for p in desc["params"]} >= {"host", "port", "timeout", "read_termination"}


def test_unknown_transport():
    with pytest.raises(TransportError):
        get_transport_class("carrier-pigeon")


def test_simulated_transport_query_and_timeout():
    t = create_transport("sim", {"model": "DMM", "latency_ms": 0, "timeout": 0.2})
    with t:
        assert "SIM-DMM" in t.query("*IDN?")
        with pytest.raises(TransportTimeout):
            t.query("NOT:A:COMMAND?")
        # the link recovers after a timeout
        assert t.query("*OPC?") == "1"


@pytest.fixture
def sim_server(request):
    prompt = getattr(request, "param", "")
    server = make_server("PSU", "127.0.0.1", 0, prompt=prompt)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1]
    server.shutdown()
    server.server_close()


def test_tcp_socket_transport(sim_server):
    t = create_transport("tcp", {"host": "127.0.0.1", "port": sim_server, "timeout": 2})
    with t:
        assert "SIM-PSU2" in t.query("*IDN?")
        t.write("VOLT 7.5")
        assert t.query("VOLT?") == "7.500"


@pytest.mark.parametrize("sim_server", ["SCPI> "], indirect=True)
def test_telnet_with_prompt_and_echo(sim_server):
    t = create_transport("telnet", {"host": "127.0.0.1", "port": sim_server, "prompt": "SCPI> ",
                                    "read_termination": "\\n", "timeout": 2})
    with t:
        assert "SIM-PSU2" in t.query("*IDN?")
        t.write("VOLT 4.2")
        assert t.query("VOLT?") == "4.200"
        assert t.query("*OPC?") == "1"


def test_telnet_negotiation_is_filtered():
    from scpistudio.core.transports.tcp_transport import DO, IAC, WILL, TelnetTransport

    class Fake(TelnetTransport):
        def __init__(self):
            super().__init__(host="x", port=1)
            self.sent = b""

            class Sock:
                def sendall(inner, data):
                    self.sent += data

            self._sock = Sock()

    t = Fake()
    out = t._filter_iac(bytes([IAC, DO, 24]) + b"he" + bytes([IAC]))
    out += t._filter_iac(bytes([WILL, 1]) + b"llo")
    assert out == b"hello"
    assert t.sent  # replied to the negotiation


def test_connection_refused_is_reported():
    t = create_transport("tcp", {"host": "127.0.0.1", "port": 1, "timeout": 0.5})
    with pytest.raises(TransportError):
        t.open()
