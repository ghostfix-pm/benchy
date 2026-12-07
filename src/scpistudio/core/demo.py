"""Demo workspace built from simulated instruments."""

from __future__ import annotations

from .models import InstrumentConfig, MonitorConfig


def demo_workspace() -> dict:
    def inst(name: str, kind: str, model: str, init: list[str] | None = None) -> InstrumentConfig:
        return InstrumentConfig(name=name, kind=kind, transport="sim",
                                params={"model": model, "latency_ms": 2.0}, init_commands=init or [])

    psu = inst("Bench PSU", "Power Supply", "PSU")
    dmm = inst("Precision DMM", "Multimeter", "DMM")
    scope = inst("Oscilloscope", "Oscilloscope", "SCOPE")
    sa = inst("Spectrum Analyzer", "Spectrum Analyzer", "SA", ["CALC:MARK1:MAX"])
    gen = inst("Signal Generator", "Signal Generator", "SIGGEN", ["APPL:SIN 10KHZ,2.0,0", "OUTP ON"])

    monitors = [
        MonitorConfig(psu.id, "MEAS:VOLT? CH1", "CH1 Voltage", "V", 5, "digital",
                      alarm_low=4.95, alarm_high=5.05),
        MonitorConfig(psu.id, "MEAS:CURR? CH1", "CH1 Current", "A", 10, "trend"),
        MonitorConfig(psu.id, "MEAS:POW? CH2", "CH2 Power", "W", 2, "analog", range_min=0, range_max=5),
        MonitorConfig(dmm.id, "MEAS:VOLT:DC?", "3V3 Rail", "V", 10, "combo", digits=6),
        MonitorConfig(dmm.id, "MEAS:FREQ?", "Mains frequency", "Hz", 20, "histogram"),
        MonitorConfig(dmm.id, "MEAS:TEMP?", "Board temperature", "°C", 2, "trend", alarm_high=25.0),
        MonitorConfig(scope.id, ":MEAS:VPP? CHAN1", "CH1 Peak-Peak", "V", 5, "analog", range_min=0, range_max=3),
        MonitorConfig(sa.id, "CALC:MARK1:Y?", "Carrier level", "dBm", 4, "combo", digits=4),
    ]
    return {
        "format": 1,
        "app": "scpistudio",
        "instruments": [i.to_dict() for i in (psu, dmm, scope, sa, gen)],
        "monitors": [m.to_dict() for m in monitors],
    }
