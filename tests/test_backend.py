import pytest

from scpistudio.core.backend import BackendError
from scpistudio.core.transports import TransportError

from .conftest import wait_for


def _add_psu(backend, latency=0.0):
    return backend.add_instrument({"name": "PSU", "kind": "Power Supply", "transport": "sim",
                                   "params": {"model": "PSU", "latency_ms": latency}})


def test_instrument_lifecycle(backend):
    inst = _add_psu(backend)
    assert inst["state"] == "disconnected"
    status = backend.connect(inst["id"])
    assert status["state"] == "connected" and "SIM-PSU2" in status["idn"]
    assert backend.query(inst["id"], "*OPC?") == "1"
    backend.disconnect(inst["id"])
    with pytest.raises(TransportError):
        backend.query(inst["id"], "*IDN?")
    backend.remove_instrument(inst["id"])
    assert backend.instruments() == []


def test_monitor_sampling_and_cursors(backend):
    inst = _add_psu(backend)
    mon = backend.add_monitor({"instrument_id": inst["id"], "query": "MEAS:VOLT? CH1", "rate_hz": 100})
    backend.start_monitor(mon["id"])  # connects automatically
    assert wait_for(lambda: backend.poll({mon["id"]: [-1, 0]})["monitors"][mon["id"]]["index"] >= 10)

    first = backend.poll({mon["id"]: [-1, 0]})["monitors"][mon["id"]]
    assert len(first["t"]) == first["index"]
    assert first["stats"]["mean"] == pytest.approx(5.0, abs=0.1)
    # incremental read returns only new samples
    wait_for(lambda: backend.poll({})["monitors"][mon["id"]]["running"])
    nxt = backend.poll({mon["id"]: [first["gen"], first["index"]]})["monitors"][mon["id"]]
    assert all(t > first["t"][-1] for t in nxt["t"])

    backend.reset_monitor(mon["id"])
    after = backend.poll({mon["id"]: [first["gen"], first["index"]]})["monitors"][mon["id"]]
    assert after["gen"] != first["gen"]
    backend.stop_monitor(mon["id"])
    assert not backend.poll({})["monitors"][mon["id"]]["running"]


def test_rate_is_limited_by_link(backend):
    inst = _add_psu(backend, latency=20)  # ~50 queries/s max
    status = backend.instruments()[0]
    assert status["max_rate_hz"] < 60
    mon = backend.add_monitor({"instrument_id": inst["id"], "query": "MEAS:VOLT?", "rate_hz": 1000})
    backend.start_monitor(mon["id"])
    assert wait_for(lambda: backend.poll({})["monitors"][mon["id"]]["rate"] > 0, timeout=3)
    import time
    time.sleep(1.0)
    rate = backend.poll({})["monitors"][mon["id"]]["rate"]
    assert 20 < rate < 60
    measured = backend.measure_link(inst["id"], "MEAS:VOLT?")
    assert measured["rtt"] > 0.015


def test_bad_query_counts_errors(backend):
    inst = _add_psu(backend)
    backend.connect(inst["id"])
    for inst_id in [inst["id"]]:
        cfg = {"instrument_id": inst_id, "query": "*IDN?", "rate_hz": 50}
        mon = backend.add_monitor(cfg)
        backend.start_monitor(mon["id"])
    assert wait_for(lambda: backend.poll({})["monitors"][mon["id"]]["errors"] > 2)
    assert "numeric" in backend.poll({})["monitors"][mon["id"]]["last_error"]


def test_version_changes_on_structure(backend):
    v0 = backend.poll({})["version"]
    inst = _add_psu(backend)
    v1 = backend.poll({})["version"]
    assert v1 != v0
    backend.update_instrument({**backend.instruments()[0], "name": "Renamed"})
    assert backend.poll({})["version"] != v1
    assert backend.instruments()[0]["name"] == "Renamed"
    with pytest.raises(BackendError):
        backend.add_monitor({"instrument_id": "nope", "query": "X?"})
    with pytest.raises(BackendError):
        backend.add_monitor({"instrument_id": inst["id"], "query": "  "})


def test_workspace_roundtrip_and_demo(backend):
    backend.load_demo()
    assert all(i["state"] == "connected" for i in backend.instruments())
    data = backend.export_workspace()
    assert len(data["instruments"]) == 5 and len(data["monitors"]) >= 5
    backend.import_workspace({"instruments": [], "monitors": []})
    assert backend.instruments() == []
    backend.import_workspace(data)
    assert [m["id"] for m in backend.monitors()] == [m["id"] for m in data["monitors"]]
    with pytest.raises(BackendError):
        backend.import_workspace({"hello": 1})
