"""Simulated lab instruments with realistic noise and drift."""

from __future__ import annotations

import math

from .base import SimInstrument, fmt, parse_bool, parse_number
from .scpi import ScpiParser


class SimPowerSupply(SimInstrument):
    key = "PSU"
    kind = "Power Supply"
    model = "SIM-PSU2"
    description = "2-channel 30 V / 3 A power supply with resistive loads"

    def reset(self) -> None:
        self.ch = 1
        self.vset = {1: 5.0, 2: 12.0}
        self.iset = {1: 1.0, 2: 0.5}
        self.out = {1: True, 2: True}
        self.load = {1: 10.0, 2: 47.0}

    def _state(self, c: int) -> tuple[float, float]:
        if not self.out.get(c):
            return 0.0, 0.0
        r = self.load[c] * (1 + 0.15 * math.sin(2 * math.pi * self.t() / 40 + c))
        v = self.vset[c]
        i = v / r
        if i > self.iset[c]:  # constant-current mode
            i = self.iset[c]
            v = i * r
        return v, i

    def setup(self, p: ScpiParser) -> None:
        def set_level(store, args):
            c = self.channel(args[1:], self.ch)
            store[c] = parse_number(args[0])

        p.add("INSTrument:NSELect", lambda a, n: setattr(self, "ch", int(parse_number(a[0]))))
        p.add("INSTrument:NSELect?", lambda a, n: str(self.ch))
        p.add("INSTrument[:SELect]", lambda a, n: setattr(self, "ch", self.channel(a, self.ch)))
        p.add("INSTrument[:SELect]?", lambda a, n: f"CH{self.ch}")
        p.add("[SOURce:]VOLTage[:LEVel][:IMMediate][:AMPLitude]", lambda a, n: set_level(self.vset, a))
        p.add("[SOURce:]VOLTage[:LEVel][:IMMediate][:AMPLitude]?",
              lambda a, n: f"{self.vset[self.channel(a, self.ch)]:.3f}")
        p.add("[SOURce:]CURRent[:LEVel][:IMMediate][:AMPLitude]", lambda a, n: set_level(self.iset, a))
        p.add("[SOURce:]CURRent[:LEVel][:IMMediate][:AMPLitude]?",
              lambda a, n: f"{self.iset[self.channel(a, self.ch)]:.3f}")
        p.add("OUTPut[:STATe]", lambda a, n: self.out.__setitem__(self.channel(a[1:], self.ch), parse_bool(a[0])))
        p.add("OUTPut[:STATe]?", lambda a, n: "1" if self.out[self.channel(a, self.ch)] else "0")
        def apply(a, n):
            self.vset[self.ch] = parse_number(a[0])
            if len(a) > 1:
                self.iset[self.ch] = parse_number(a[1])

        p.add("APPLy", apply)
        p.add("APPLy?", lambda a, n: f'"{self.vset[self.ch]:.3f},{self.iset[self.ch]:.3f}"')

        def meas_v(a, n):
            v, _ = self._state(self.channel(a, self.ch))
            return f"{v + self.noise(0.0004) + self.spike(0.01):.5f}"

        def meas_i(a, n):
            _, i = self._state(self.channel(a, self.ch))
            return f"{max(0.0, i + self.noise(0.00015)):.5f}"

        def meas_p(a, n):
            v, i = self._state(self.channel(a, self.ch))
            return f"{v * i + self.noise(0.002):.4f}"

        p.add("MEASure[:SCALar]:VOLTage[:DC]?", meas_v)
        p.add("MEASure[:SCALar]:CURRent[:DC]?", meas_i)
        p.add("MEASure[:SCALar]:POWer[:DC]?", meas_p)


class SimMultimeter(SimInstrument):
    key = "DMM"
    kind = "Multimeter"
    model = "SIM-DMM6"
    description = "6.5 digit multimeter"

    FUNCS = ["VOLT:DC", "VOLT:AC", "CURR:DC", "CURR:AC", "RES", "FRES", "FREQ", "TEMP"]

    def reset(self) -> None:
        self.func = "VOLT:DC"

    def value(self, func: str) -> float:
        temp = 24.5 + self.wander(0.8, 300) + self.noise(0.01)
        if func == "VOLT:DC":
            return 3.3 + self.wander(0.004, 60) + self.noise(0.0003) + self.spike(0.004)
        if func == "VOLT:AC":
            return 230.0 + self.wander(1.5, 90) + self.noise(0.08)
        if func == "CURR:DC":
            return 0.125 + self.wander(0.01, 30) + self.noise(0.0002) + self.spike(0.002)
        if func == "CURR:AC":
            return 0.5 + self.noise(0.001)
        if func in ("RES", "FRES"):
            return 10000.0 * (1 + 0.0039 * (temp - 25.0)) + self.noise(0.3 if func == "FRES" else 0.8)
        if func == "FREQ":
            return 50.0 + self.wander(0.02, 120) + self.noise(0.002)
        if func == "TEMP":
            return temp
        raise ValueError(func)

    def setup(self, p: ScpiParser) -> None:
        specs = {
            "VOLT:DC": "VOLTage[:DC]", "VOLT:AC": "VOLTage:AC", "CURR:DC": "CURRent[:DC]",
            "CURR:AC": "CURRent:AC", "RES": "RESistance", "FRES": "FRESistance",
            "FREQ": "FREQuency", "TEMP": "TEMPerature",
        }
        for func, spec in specs.items():
            p.add(f"MEASure:{spec}?", lambda a, n, f=func: fmt(self.value(f)))
            p.add(f"CONFigure:{spec}", lambda a, n, f=func: setattr(self, "func", f))
        p.add("CONFigure?", lambda a, n: f'"{self.func} +1.000000E+01,+1.000000E-06"')

        aliases = {"VOLT": "VOLT:DC", "CURR": "CURR:DC", "FRES": "FRES", "RES": "RES",
                   "FREQ": "FREQ", "TEMP": "TEMP"}

        def set_func(a, n):
            name = a[0].strip('"').upper().replace("VOLTAGE", "VOLT").replace("CURRENT", "CURR")
            if name in self.FUNCS:
                self.func = name
            elif name[:4] in aliases:
                self.func = aliases[name[:4]]
            else:
                raise ValueError(name)

        p.add("[SENSe:]FUNCtion[:ON]", set_func)
        p.add("[SENSe:]FUNCtion[:ON]?", lambda a, n: f'"{self.func}"')
        p.add("READ?", lambda a, n: fmt(self.value(self.func)))
        p.add("FETCh?", lambda a, n: fmt(self.value(self.func)))
        p.add("INITiate[:IMMediate]", lambda a, n: None)


class SimSignalGenerator(SimInstrument):
    key = "SIGGEN"
    kind = "Signal Generator"
    model = "SIM-AWG2"
    description = "Function / arbitrary waveform generator"

    SHAPES = ["SIN", "SQU", "RAMP", "PULS", "NOIS", "DC"]

    def reset(self) -> None:
        self.func = "SIN"
        self.freq = 1000.0
        self.ampl = 1.0
        self.offset = 0.0
        self.out = False

    def _shape(self, text: str) -> str:
        text = text.upper()
        for s in self.SHAPES:
            if text.startswith(s[:3]):
                return s
        raise ValueError(text)

    def setup(self, p: ScpiParser) -> None:
        p.add("[SOURce#:]FREQuency[:CW]", lambda a, n: setattr(self, "freq", parse_number(a[0])))
        p.add("[SOURce#:]FREQuency[:CW]?", lambda a, n: fmt(self.freq))
        p.add("[SOURce#:]VOLTage[:AMPLitude]", lambda a, n: setattr(self, "ampl", parse_number(a[0])))
        p.add("[SOURce#:]VOLTage[:AMPLitude]?", lambda a, n: fmt(self.ampl))
        p.add("[SOURce#:]VOLTage:OFFSet", lambda a, n: setattr(self, "offset", parse_number(a[0])))
        p.add("[SOURce#:]VOLTage:OFFSet?", lambda a, n: fmt(self.offset))
        p.add("[SOURce#:]FUNCtion[:SHAPe]", lambda a, n: setattr(self, "func", self._shape(a[0])))
        p.add("[SOURce#:]FUNCtion[:SHAPe]?", lambda a, n: self.func)
        p.add("OUTPut#[:STATe]", lambda a, n: setattr(self, "out", parse_bool(a[0])))
        p.add("OUTPut#[:STATe]?", lambda a, n: "1" if self.out else "0")

        def apply(shape):
            def handler(a, n):
                self.func = shape
                if len(a) > 0:
                    self.freq = parse_number(a[0])
                if len(a) > 1:
                    self.ampl = parse_number(a[1])
                if len(a) > 2:
                    self.offset = parse_number(a[2])
            return handler

        p.add("[SOURce#:]APPLy:SINusoid", apply("SIN"))
        p.add("[SOURce#:]APPLy:SQUare", apply("SQU"))
        p.add("[SOURce#:]APPLy:RAMP", apply("RAMP"))
        p.add("[SOURce#:]APPLy?", lambda a, n: f'"{self.func} {fmt(self.freq)},{fmt(self.ampl)},{fmt(self.offset)}"')


class SimOscilloscope(SimInstrument):
    key = "SCOPE"
    kind = "Oscilloscope"
    model = "SIM-OSC4"
    description = "4-channel 200 MHz oscilloscope"

    ITEMS = {
        "VPP": "VPP", "VAMPlitude": "VAMP", "VMAX": "VMAX", "VMIN": "VMIN", "VAVerage": "VAVG",
        "VRMS": "VRMS", "FREQuency": "FREQ", "PERiod": "PER", "RISetime": "RISE",
        "FALLtime": "FALL", "PDUTycycle": "DUTY",
    }

    def reset(self) -> None:
        self.source = 1
        self.running = True
        self.timebase = 1e-3
        self.scales = {c: 1.0 for c in range(1, 5)}
        self.signals = {
            1: {"shape": "sine", "freq": 1e3, "vpp": 2.0, "offset": 0.0},
            2: {"shape": "square", "freq": 10e3, "vpp": 3.3, "offset": 1.65},
            3: {"shape": "ramp", "freq": 50.0, "vpp": 1.0, "offset": 0.0},
            4: {"shape": "sine", "freq": 13.56e6, "vpp": 0.2, "offset": 0.0},
        }

    def measure(self, item: str, ch: int) -> float:
        s = self.signals[ch]
        vpp = s["vpp"] * (1 + self.wander(0.01, 30, ch)) + self.noise(0.004 * s["vpp"])
        freq = s["freq"] * (1 + self.wander(5e-5, 60, ch)) + self.noise(s["freq"] * 1e-5)
        off = s["offset"] + self.noise(0.002)
        rms_ac = {"sine": vpp / (2 * math.sqrt(2)), "square": vpp / 2, "ramp": vpp / (2 * math.sqrt(3))}[s["shape"]]
        item = item.upper()
        if item.startswith("VPP"):
            return vpp
        if item.startswith(("VAMP", "AMPL")):
            return vpp * (0.98 if s["shape"] == "square" else 1.0)
        if item.startswith("VMAX"):
            return off + vpp / 2
        if item.startswith("VMIN"):
            return off - vpp / 2
        if item.startswith(("VAV", "MEAN")):
            return off
        if item.startswith(("VRMS", "RMS")):
            return math.sqrt(off**2 + rms_ac**2)
        if item.startswith("FREQ"):
            return freq
        if item.startswith("PER"):
            return 1.0 / freq
        if item.startswith(("RIS", "FALL")):
            return 0.35 / 200e6 + abs(self.noise(1e-10))
        if item.startswith(("PDUT", "DUTY")):
            return 50.0 + self.noise(0.05)
        raise ValueError(item)

    def setup(self, p: ScpiParser) -> None:
        for spec, item in self.ITEMS.items():
            p.add(f"MEASure[:IMMediate]:{spec}?",
                  lambda a, n, it=item: fmt(self.measure(it, self.channel(a, self.source))))
        p.add("MEASure:ITEM?", lambda a, n: fmt(self.measure(a[0], self.channel(a[1:], self.source))))
        p.add("MEASure:SOURce", lambda a, n: setattr(self, "source", self.channel(a, self.source)))
        p.add("MEASure:SOURce?", lambda a, n: f"CHAN{self.source}")
        p.add("CHANnel#:SCALe", lambda a, n: self.scales.__setitem__(n[0], parse_number(a[0])))
        p.add("CHANnel#:SCALe?", lambda a, n: fmt(self.scales[n[0]]))
        p.add("CHANnel#:DISPlay", lambda a, n: None)
        p.add("TIMebase[:MAIN]:SCALe", lambda a, n: setattr(self, "timebase", parse_number(a[0])))
        p.add("TIMebase[:MAIN]:SCALe?", lambda a, n: fmt(self.timebase))
        p.add("RUN", lambda a, n: setattr(self, "running", True))
        p.add("STOP", lambda a, n: setattr(self, "running", False))
        p.add("SINGle", lambda a, n: None)
        p.add("AUToscale", lambda a, n: None)
        p.add("TRIGger:STATus?", lambda a, n: "TD" if self.running else "STOP")
        p.add("ACQuire:SRATe?", lambda a, n: fmt(1e9))


class SimSpectrumAnalyzer(SimInstrument):
    key = "SA"
    kind = "Spectrum Analyzer"
    model = "SIM-SA3"
    description = "9 kHz - 3 GHz spectrum analyzer with a 100 MHz carrier"

    def reset(self) -> None:
        self.center = 100e6
        self.span = 10e6
        self.rbw = 10e3
        self.ref = 0.0
        self.markers = {1: 100e6}

    def _carrier(self) -> tuple[float, float]:
        return 100e6 + self.wander(800, 45), -12.0 + self.wander(0.4, 25) + self.noise(0.06)

    def power_at(self, f: float) -> float:
        cf, cp = self._carrier()
        sigma = self.rbw / 2.355
        signal = 10 ** (cp / 10) * math.exp(-((f - cf) ** 2) / (2 * sigma**2))
        floor = 10 ** ((-95 + self.noise(1.5)) / 10)
        return 10 * math.log10(signal + floor)

    def setup(self, p: ScpiParser) -> None:
        def setter(attr):
            return lambda a, n: setattr(self, attr, parse_number(a[0]))

        p.add("[SENSe:]FREQuency:CENTer", setter("center"))
        p.add("[SENSe:]FREQuency:CENTer?", lambda a, n: fmt(self.center))
        p.add("[SENSe:]FREQuency:SPAN", setter("span"))
        p.add("[SENSe:]FREQuency:SPAN?", lambda a, n: fmt(self.span))
        p.add("[SENSe:]FREQuency:STARt?", lambda a, n: fmt(self.center - self.span / 2))
        p.add("[SENSe:]FREQuency:STOP?", lambda a, n: fmt(self.center + self.span / 2))
        p.add("[SENSe:]BANDwidth[:RESolution]", setter("rbw"))
        p.add("[SENSe:]BANDwidth[:RESolution]?", lambda a, n: fmt(self.rbw))
        p.add("DISPlay[:WINDow]:TRACe:Y[:SCALe]:RLEVel", setter("ref"))
        p.add("DISPlay[:WINDow]:TRACe:Y[:SCALe]:RLEVel?", lambda a, n: fmt(self.ref))

        def peak(a, n):
            step = self.span / 1000
            self.markers[n[0]] = round(self._carrier()[0] / step) * step

        p.add("CALCulate:MARKer#:MAXimum[:PEAK]", peak)
        p.add("CALCulate:MARKer#:STATe", lambda a, n: self.markers.setdefault(n[0], self.center) and None)
        p.add("CALCulate:MARKer#:X", lambda a, n: self.markers.__setitem__(n[0], parse_number(a[0])))
        p.add("CALCulate:MARKer#:X?", lambda a, n: fmt(self.markers.get(n[0], self.center)))
        p.add("CALCulate:MARKer#:Y?", lambda a, n: f"{self.power_at(self.markers.get(n[0], self.center)):.3f}")
        p.add("MEASure:CHPower?", lambda a, n: f"{self._carrier()[1] + 0.2:.3f}")

        def trace(a, n):
            start = self.center - self.span / 2
            return ",".join(f"{self.power_at(start + i * self.span / 400):.2f}" for i in range(401))

        p.add("TRACe[:DATA]?", trace)


SIM_MODELS: dict[str, type[SimInstrument]] = {
    cls.key: cls
    for cls in (SimPowerSupply, SimMultimeter, SimSignalGenerator, SimOscilloscope, SimSpectrumAnalyzer)
}


def create_sim(key: str) -> SimInstrument:
    try:
        return SIM_MODELS[key.upper()]()
    except KeyError:
        raise ValueError(f"Unknown simulated model '{key}'. Choose one of {', '.join(SIM_MODELS)}") from None
