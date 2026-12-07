import math

import pytest

from scpistudio.core.parsing import parse_value
from scpistudio.core.statistics import RunningStats, window_stats
from scpistudio.core.units import format_eng


@pytest.mark.parametrize("response,field,expected", [
    ("+1.234500E+00", 0, 1.2345),
    ("3.3", 0, 3.3),
    ("12.5 V", 0, 12.5),
    ('"5.000,1.000"', 1, 1.0),
    ("CH1,0.25,ON", 1, 0.25),
    ("ON", 0, 1.0),
    ("OFF", 0, 0.0),
    ("-.5e-3", 0, -0.0005),
])
def test_parse_value(response, field, expected):
    assert parse_value(response, field) == pytest.approx(expected)


def test_parse_value_overload_and_errors():
    assert math.isnan(parse_value("9.9E37"))
    with pytest.raises(ValueError):
        parse_value("hello")
    with pytest.raises(ValueError):
        parse_value("1,2", 5)


@pytest.mark.parametrize("value,unit,digits,text", [
    (0.012345, "V", 5, "12.345 mV"),
    (1234.5, "Hz", 5, "1.2345 kHz"),
    (999.9999, "V", 5, "1.0000 kV"),
    (-11.67, "dBm", 4, "-11.67 dBm"),
    (0.0, "A", 4, "0.000 A"),
    (24.5, "°C", 3, "24.5 °C"),
    (math.nan, "V", 5, "----- V"),
])
def test_format_eng(value, unit, digits, text):
    assert format_eng(value, unit, digits) == text


def test_running_stats_matches_reference():
    import statistics

    data = [1.0, 2.0, 4.0, 8.0, 16.0, math.nan]
    s = RunningStats()
    for i, v in enumerate(data):
        s.add(v, float(i))
    finite = data[:-1]
    assert s.count == 5
    assert s.mean == pytest.approx(statistics.mean(finite))
    assert s.std == pytest.approx(statistics.stdev(finite))
    assert s.min == 1 and s.max == 16 and s.p2p == 15
    assert s.rms == pytest.approx(math.sqrt(sum(v * v for v in finite) / 5))
    assert s.to_dict()["duration"] == 5.0
    s.reset()
    assert s.count == 0 and math.isnan(s.mean)


def test_window_stats_slope():
    t = [0, 1, 2, 3, 4]
    v = [1, 3, 5, 7, 9]
    w = window_stats(t, v)
    assert w["median"] == 5
    assert w["slope"] == pytest.approx(2.0)
