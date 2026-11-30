"""Offline unit tests: aggregate, srad, splice, wthwrite (no BigQuery needed).

Moved from weathernext-data/tests. Run: .venv/bin/python -m pytest tests/weather -q
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tokki.weather.weathernext import aggregate, nasapower, splice, srad, wthwrite


def _synth_6hourly(days=3, start="2026-03-01"):
    """4 samples/day; temp a clean diurnal-ish cycle, 1mm rain each 06Z step."""
    times = pd.date_range(start, periods=days * 4, freq="6h", tz="UTC")
    # 00,06,12,18 Z -> pick values so daily max/min are known
    pattern_k = np.array([288.0, 290.0, 300.0, 292.0])  # min 288K, max 300K
    t2m = np.tile(pattern_k, days)
    precip = np.tile([0.0, 0.001, 0.0, 0.0], days)  # 1 mm/day at 06Z
    return pd.DataFrame({
        "valid_time": times, "t2m": t2m, "precip": precip,
        "u10": np.full(days * 4, 3.0), "v10": np.full(days * 4, 4.0),  # |v|=5 m/s
    })


def test_to_daily_basic():
    df = aggregate.to_daily(_synth_6hourly(3), offset_hours=0)
    assert len(df) == 3
    assert np.allclose(df["TMAX"], 300.0 - 273.15)
    assert np.allclose(df["TMIN"], 288.0 - 273.15)
    assert np.allclose(df["RAIN"], 1.0)                    # 0.001 m -> 1 mm
    assert np.allclose(df["WIND"], 5.0 * 86.4)             # 5 m/s -> km/day
    assert df["complete"].all()


def test_to_daily_flags_incomplete():
    df = _synth_6hourly(2).iloc[:-1]  # drop last sample -> day 2 incomplete
    out = aggregate.to_daily(df, offset_hours=0)
    assert not out["complete"].iloc[-1]


def test_rain_clamped_nonnegative():
    df = _synth_6hourly(1)
    df.loc[1, "precip"] = -1e-6
    out = aggregate.to_daily(df, offset_hours=0)
    assert (out["RAIN"] >= 0).all()


def test_extraterrestrial_radiation_range():
    # Equator, equinox-ish: Ra ~ 36-38 MJ/m2/day.
    ra = srad.extraterrestrial_radiation(0.0, [80])
    assert 34 < ra[0] < 40


def test_estimate_srad_bounds():
    doy = np.arange(1, 366)
    tmax = np.full(365, 30.0)
    tmin = np.full(365, 15.0)
    rs = srad.estimate_srad(-1.0, doy, tmax, tmin, {"method": "hargreaves"})
    ra = srad.extraterrestrial_radiation(-1.0, doy)
    assert np.all(rs >= 0) and np.all(rs <= ra + 1e-9)
    assert np.all(rs > 0)  # nonzero temp range -> nonzero SRAD


def test_srad_zero_when_no_temp_range():
    rs = srad.estimate_srad(0.0, [100], [25.0], [25.0], {"method": "hargreaves"})
    assert rs[0] == 0.0


def test_bristow_campbell_runs():
    rs = srad.estimate_srad(10.0, [150], [32.0], [18.0],
                            {"method": "bristow_campbell",
                             "bristow_campbell": {"A": 0.75, "B": 0.1, "C": 2.0}})
    assert rs[0] > 0


def _daily_frame(dates, tmax=28.0, tmin=15.0, rain=0.0):
    return pd.DataFrame({
        "date": dates, "TMAX": tmax, "TMIN": tmin, "RAIN": rain,
        "WIND": 100.0, "n": 4, "complete": True,
    })


def test_splice_continuous_and_prefers_history():
    hist = _daily_frame([date(2026, 3, 1), date(2026, 3, 2)], tmax=28.0)
    fc = _daily_frame([date(2026, 3, 2), date(2026, 3, 3)], tmax=99.0)  # overlap
    out = splice.splice(hist, fc)
    assert list(out["date"]) == [date(2026, 3, 1), date(2026, 3, 2), date(2026, 3, 3)]
    # overlap day 03-02 keeps history value (28.0), not forecast 99.0
    assert out.loc[out["date"] == date(2026, 3, 2), "TMAX"].iloc[0] == 28.0
    assert splice.seam_date(out) == date(2026, 3, 3)


def test_splice_rejects_gap():
    hist = _daily_frame([date(2026, 3, 1)])
    fc = _daily_frame([date(2026, 3, 3)])  # 03-02 missing
    with pytest.raises(ValueError, match="gap"):
        splice.splice(hist, fc)


def test_render_wth_format():
    dates = pd.date_range("2026-03-01", periods=5, freq="D").date
    daily = _daily_frame(list(dates), tmax=28.0, tmin=15.0, rain=2.0)
    daily["SRAD"] = 18.0
    text = wthwrite.render_wth(daily, name="Test", insi="TEST",
                               lat=-1.286, lon=36.817, elev=1795)
    lines = text.splitlines()
    assert lines[0].startswith("*WEATHER DATA")
    assert lines[2] == "@ INSI      LAT     LONG   ELEV   TAV   AMP REFHT WNDHT"
    assert lines[4].startswith("@  DATE")
    # first data row: YYYYDDD for 2026-03-01 = 2026060 (day-of-year 60)
    first = lines[5]
    assert first.startswith("2026060")
    # 7-char date + 5 numeric fields of width 6 = 37 chars
    assert len(first) == 7 + 6 * 5


def test_nasapower_parse_drops_fill():
    payload = {"properties": {"parameter": {"ALLSKY_SFC_SW_DWN": {
        "20260701": 17.96, "20260702": 21.32, "20260703": -999.0}}}}
    s = nasapower.parse(payload, "ALLSKY_SFC_SW_DWN")
    assert len(s) == 2                       # the -999 day is dropped
    assert s[date(2026, 7, 1)] == 17.96
    assert date(2026, 7, 3) not in s.index


def test_nasapower_apply_override():
    dates = [date(2026, 7, 1), date(2026, 7, 2), date(2026, 7, 3)]
    base = [15.0, 15.0, 15.0]               # temperature-estimate fallback
    power = pd.Series({date(2026, 7, 1): 20.0, date(2026, 7, 3): 22.0})
    out, n = nasapower.apply_override(dates, base, power)
    assert n == 2
    assert list(out) == [20.0, 15.0, 22.0]  # day 2 keeps the estimate


def test_tav_amp_from_two_months():
    dates = list(pd.date_range("2026-01-01", periods=31, freq="D").date) + \
            list(pd.date_range("2026-07-01", periods=31, freq="D").date)
    daily = pd.DataFrame({"date": dates, "TMAX": [20.0] * 31 + [40.0] * 31,
                          "TMIN": [10.0] * 31 + [30.0] * 31})
    tav, amp = wthwrite.compute_tav_amp(daily)
    assert tav == pytest.approx(25.0, abs=0.1)   # mean of 15 and 35
    assert amp == pytest.approx(10.0, abs=0.1)   # (35-15)/2
