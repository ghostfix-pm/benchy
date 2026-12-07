import pytest

from scpistudio.core.parsing import parse_value
from scpistudio.simulator import SIM_MODELS, create_sim
from scpistudio.simulator.base import parse_number
from scpistudio.simulator.scpi import compile_header


@pytest.mark.parametrize("spec,header,matches", [
    ("MEASure[:SCALar]:VOLTage[:DC]?", "MEAS:VOLT?", True),
    ("MEASure[:SCALar]:VOLTage[:DC]?", ":measure:scalar:voltage:dc?", True),
    ("MEASure[:SCALar]:VOLTage[:DC]?", "MEASU:VOLT?", False),
    ("MEASure[:SCALar]:VOLTage[:DC]?", "MEAS:VOLT", False),
    ("CALCulate:MARKer#:Y?", "CALC:MARK2:Y?", True),
    ("*IDN?", "*idn?", True),
])
def test_header_matching(spec, header, matches):
    assert bool(compile_header(spec).match(header)) is matches


@pytest.mark.parametrize("arg,value", [("10KHZ", 1e4), ("2.5MHZ", 2.5e6), ("100mV", 0.1), ("1.5", 1.5), ("3MA", 3e-3), ("2MAHZ", 2e6)])
def test_parse_number(arg, value):
    assert parse_number(arg) == pytest.approx(value)


@pytest.mark.parametrize("key", list(SIM_MODELS))
def test_every_model_identifies(key):
    sim = create_sim(key)
    idn = sim.handle("*IDN?")
    assert sim.model in idn
    assert sim.handle("SYST:ERR?").startswith("+0")


def test_unknown_command_sets_error():
    sim = create_sim("PSU")
    assert sim.handle("BOGUS:CMD?") is None
    assert sim.handle("SYST:ERR?").startswith("-113")


def test_power_supply_physics():
    sim = create_sim("PSU")
    sim.handle("INST:NSEL 1")
    sim.handle("VOLT 3.0")
    assert sim.handle("VOLT?") == "3.000"
    assert parse_value(sim.handle("MEAS:VOLT?")) == pytest.approx(3.0, abs=0.05)
    sim.handle("OUTP OFF")
    assert parse_value(sim.handle("MEAS:VOLT?")) == pytest.approx(0.0, abs=0.05)
    assert sim.handle("OUTP?") == "0"


def test_presets_answer_on_matching_simulators():
    from scpistudio.core.presets import PRESETS

    for kind, model in [("Power Supply", "PSU"), ("Multimeter", "DMM"), ("Signal Generator", "SIGGEN"),
                        ("Oscilloscope", "SCOPE"), ("Spectrum Analyzer", "SA")]:
        sim = create_sim(model)
        for label, query, _ in PRESETS[kind]:
            answer = sim.handle(query)
            assert answer is not None, f"{model} does not answer preset {label!r}: {query}"
            parse_value(answer)
