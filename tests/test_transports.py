import threading

import pytest

from benchy.core.transports import (
    TransportError,
    TransportTimeout,
    create_transport,
    get_transport_class,
    transport_classes,
)
from benchy.simulator.server import make_server


def test_registry_lists_builtin_transports():
    names = [cls.name for cls in transport_classes()]
    for expected in ("serial", "visa", "telnet", "tcp", "sim"):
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
    from benchy.core.transports.tcp_transport import DO, IAC, WILL, TelnetTransport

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


def test_visa_socket_resource_against_simulator(sim_server):
    """Real pyvisa-py stack (TCPIP SOCKET) talking to the simulated instrument."""
    pytest.importorskip("pyvisa_py")
    resource = f"TCPIP0::127.0.0.1::{sim_server}::SOCKET"
    t = create_transport("visa", {"resource": resource, "library": "@py", "timeout": 1.0})
    with t:
        assert "SIM-PSU2" in t.query("*IDN?")
        t.write("VOLT 2.5")
        assert t.query("VOLT?") == "2.500"
        with pytest.raises(TransportTimeout):
            t.query("NO:SUCH:CMD?", timeout=0.3)
        assert t.query("*OPC?") == "1"


def test_visa_errors_are_friendly():
    pytest.importorskip("pyvisa_py")
    with pytest.raises(TransportError, match="No VISA resource"):
        create_transport("visa", {"resource": ""}).open()
    with pytest.raises(TransportError):
        create_transport("visa", {"resource": "USB0::0xDEAD::0xBEEF::NOPE::INSTR", "timeout": 0.5}).open()


def test_visa_listing_puts_usb_first(monkeypatch):
    from benchy.core.transports import visa_transport as vt

    class FakeRM:
        def list_resources(self, query):
            return ("ASRL/dev/ttyS0::INSTR", "GPIB0::12::INSTR", "USB0::0x1::0x2::SN::INSTR", "TCPIP0::1.2.3.4::INSTR")

    monkeypatch.setattr(vt, "resource_manager", lambda lib: FakeRM())
    vt._listing_cache.clear()
    assert vt.list_resources("@py")[0].startswith("USB")
    assert vt.list_resources("@py")[-1].startswith("ASRL")
    vt._listing_cache.clear()


def test_visa_typed_usb_address_matches_detected_one():
    from benchy.core.transports.visa_transport import find_listed_resource

    listed = ["USB0::6833::1416::DS1ED104202660\x00::0::INSTR", "TCPIP0::10.0.0.5::INSTR"]
    detected = listed[0]
    # typed without the hidden NUL, with hex ids, lower case, or without the interface number
    for typed in ("USB0::6833::1416::DS1ED104202660::0::INSTR",
                  "USB0::0x1AB1::0x0588::DS1ED104202660::INSTR",
                  "usb0::0x1ab1::0x0588::ds1ed104202660::0::INSTR"):
        assert find_listed_resource(typed, listed) == detected
    assert find_listed_resource("USB0::0x1AB1::0x0588::OTHER::INSTR", listed) is None
    assert find_listed_resource("USB0::0x1AB1::0x0588::DS1ED104202660::1::INSTR", listed) is None
    assert find_listed_resource("TCPIP0::10.0.0.5::INSTR", listed) is None


def test_visa_open_falls_back_to_detected_usb_address(monkeypatch):
    pytest.importorskip("pyvisa")
    from benchy.core.transports import visa_transport

    detected = "USB0::6833::1416::DS1ED104202660\x00::0::INSTR"
    opened = []

    class FakeResource:
        timeout = write_termination = read_termination = None

        def close(self):
            pass

    class FakeManager:
        def open_resource(self, resource):
            if resource != detected:
                raise ValueError("No device found.")  # what pyvisa-py raises
            opened.append(resource)
            return FakeResource()

        def list_resources(self, query="?*::INSTR"):
            return [detected]

    monkeypatch.setattr(visa_transport, "resource_manager", lambda library: FakeManager())
    monkeypatch.setattr(visa_transport, "_listing_cache", {})
    t = create_transport("visa", {"resource": "USB0::0x1AB1::0x0588::DS1ED104202660::INSTR", "library": "@py"})
    t.open()
    assert opened == [detected]
    t.close()
    with pytest.raises(TransportError, match="No device found"):
        create_transport("visa", {"resource": "USB0::0x1AB1::0x0588::OTHER::INSTR", "library": "@py"}).open()
