"""Common SCPI queries per instrument kind, offered as presets in the GUI.

Exact syntax varies between vendors; presets are a starting point the user can
edit. Add your favourite instruments here.
"""

from __future__ import annotations

# kind -> list of (label, query, unit)
PRESETS: dict[str, list[tuple[str, str, str]]] = {
    "Power Supply": [
        ("Output voltage", "MEAS:VOLT?", "V"),
        ("Output current", "MEAS:CURR?", "A"),
        ("Output power", "MEAS:POW?", "W"),
        ("CH1 voltage", "MEAS:VOLT? CH1", "V"),
        ("CH1 current", "MEAS:CURR? CH1", "A"),
        ("CH2 voltage", "MEAS:VOLT? CH2", "V"),
        ("CH2 current", "MEAS:CURR? CH2", "A"),
        ("Voltage setpoint", "VOLT?", "V"),
        ("Current limit", "CURR?", "A"),
        ("Output state", "OUTP?", ""),
    ],
    "Multimeter": [
        ("DC voltage", "MEAS:VOLT:DC?", "V"),
        ("AC voltage", "MEAS:VOLT:AC?", "V"),
        ("DC current", "MEAS:CURR:DC?", "A"),
        ("AC current", "MEAS:CURR:AC?", "A"),
        ("Resistance (2W)", "MEAS:RES?", "Ω"),
        ("Resistance (4W)", "MEAS:FRES?", "Ω"),
        ("Frequency", "MEAS:FREQ?", "Hz"),
        ("Temperature", "MEAS:TEMP?", "°C"),
        ("Reading (current function)", "READ?", ""),
    ],
    "Signal Generator": [
        ("Frequency", "FREQ?", "Hz"),
        ("Amplitude", "VOLT?", "Vpp"),
        ("Offset", "VOLT:OFFS?", "V"),
        ("Output state", "OUTP?", ""),
    ],
    "Oscilloscope": [
        ("CH1 peak-peak", ":MEAS:VPP? CHAN1", "V"),
        ("CH1 RMS", ":MEAS:VRMS? CHAN1", "V"),
        ("CH1 mean", ":MEAS:VAV? CHAN1", "V"),
        ("CH1 frequency", ":MEAS:FREQ? CHAN1", "Hz"),
        ("CH1 period", ":MEAS:PER? CHAN1", "s"),
        ("CH2 peak-peak", ":MEAS:VPP? CHAN2", "V"),
        ("CH2 frequency", ":MEAS:FREQ? CHAN2", "Hz"),
        ("Rigol style item", ":MEAS:ITEM? VPP,CHAN1", "V"),
    ],
    "Spectrum Analyzer": [
        ("Marker 1 level", "CALC:MARK1:Y?", "dBm"),
        ("Marker 1 frequency", "CALC:MARK1:X?", "Hz"),
        ("Channel power", "MEAS:CHP?", "dBm"),
        ("Center frequency", "FREQ:CENT?", "Hz"),
    ],
    "Electronic Load": [
        ("Voltage", "MEAS:VOLT?", "V"),
        ("Current", "MEAS:CURR?", "A"),
        ("Power", "MEAS:POW?", "W"),
    ],
    "Other": [
        ("Identification (test)", "*IDN?", ""),
    ],
}

COMMON_UNITS = ["V", "mV", "A", "mA", "W", "Ω", "Hz", "s", "°C", "dBm", "dB", "%", "Vpp", ""]


def presets_for(kind: str) -> list[tuple[str, str, str]]:
    return PRESETS.get(kind, []) + ([] if kind == "Other" else PRESETS["Other"])
