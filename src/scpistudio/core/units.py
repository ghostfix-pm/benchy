"""Engineering-notation formatting (1.2345 mV, 47.000 kOhm...)."""

from __future__ import annotations

import math

_PREFIXES = {-15: "f", -12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}
# Units where an SI prefix would be wrong or confusing.
NO_PREFIX_UNITS = {"dB", "dBm", "dBc", "dBV", "dBuV", "%", "°C", "°F", "°", "ppm", "K"}


def split_eng(value: float | None, unit: str = "", digits: int = 5) -> tuple[str, str]:
    """Return (number, prefixed unit) e.g. (``"12.345"``, ``"mV"``)."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return "-----", unit
    if math.isinf(value):
        return "OVL" if value > 0 else "-OVL", unit
    digits = max(1, int(digits))
    if unit in NO_PREFIX_UNITS or value == 0:
        decimals = max(0, digits - _int_digits(value))
        return f"{value:.{decimals}f}", unit

    exp = int(math.floor(math.log10(abs(value)) / 3) * 3)
    exp = max(-15, min(12, exp))
    scaled = value / 10**exp
    decimals = max(0, digits - _int_digits(scaled))
    if abs(round(scaled, decimals)) >= 1000 and exp < 12:
        exp += 3
        scaled = value / 10**exp
        decimals = max(0, digits - _int_digits(scaled))
    return f"{scaled:.{decimals}f}", f"{_PREFIXES[exp]}{unit}"


def format_eng(value: float | None, unit: str = "", digits: int = 5) -> str:
    number, unit_text = split_eng(value, unit, digits)
    return f"{number} {unit_text}".rstrip()


def _int_digits(value: float) -> int:
    v = abs(value)
    return 1 if v < 1 else int(math.floor(math.log10(v))) + 1
