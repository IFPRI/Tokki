"""Offline tests for the Open-Meteo generator (fake client, no network).

Run: .venv/bin/python -m pytest tests/weather -q
"""
from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd

from tokki.weather import openmeteo as om
from tokki.weather.wth import read_wth_data


class FakeClient:
    """Answers like Open-Meteo: deterministic values per location, logs every call."""

    def __init__(self, null_after: date | None = None):
        self.calls = []
        self.key = "fake"
        self.spent = 0.0
        self.remaining = None
        self.null_after = null_after

    def fetch(self, locs, start, end):
        self.calls.append((tuple(locs), start, end))
        days = pd.date_range(start, end).date
        self.spent += len(locs) * om.call_cost(len(days))
        payload = []
        for lat, lon in locs:
            def v(base):
                return [None if (self.null_after and d > self.null_after) else
                        round(base + d.timetuple().tm_yday / 100, 2) for d in days]
            payload.append({"latitude": lat + 0.01, "longitude": lon - 0.01,
                            "elevation": 123.0,
                            "daily": {"time": [d.isoformat() for d in days],
                                      "temperature_2m_max": v(30), "temperature_2m_min": v(20),
                                      "precipitation_sum": v(1), "shortwave_radiation_sum": v(15)}})
        return om.parse_response(payload, locs)


CELLS = pd.DataFrame({"cell5m": [5535317, 5548286], "x": [-63.5417, -63.2083],
                      "y": [-16.7917, -16.875]})


def test_call_cost_matches_header():
    # Values observed from X-RateLimit-Cost on the live API (2026-11-30).
    assert abs(om.call_cost(366) - 10.457143) < 1e-5
    assert abs(om.call_cost(11323) - 323.51428) < 1e-4
    assert om.call_cost(3) == 1.0


def test_snap_dedupes_cells():
    c = pd.DataFrame({"cell5m": [1, 2, 3], "x": [-63.5417, -63.4583, -62.0417],
                      "y": [-16.7917, -16.7917, -16.7917]})
    assert len(set(om.cell_locations(c, None))) == 3
    locs = om.cell_locations(c, 0.25)
    assert locs[0] == locs[1] == (-16.75, -63.5)
    assert len(set(locs)) == 2


def test_generate_cache_and_resume(tmp_path):
    out, cache = tmp_path / "w", tmp_path / "c"
    fc = FakeClient()
    rc = om.generate(CELLS, date(2015, 1, 1), date(2016, 12, 31), out, cache,
                     client=fc, insi="BOLI", today=date(2026, 11, 30))
    assert rc == 0 and len(fc.calls) == 1          # both cells, one request
    df = read_wth_data(out / "5535317.WTH")
    assert len(df) == 731 and df["DATE"].iloc[0] == "2015001"
    assert df["TMAX"].iloc[0] == 30.0 and df["SRAD"].iloc[-1] == 18.7
    head = (out / "5535317.WTH").read_text().splitlines()[2]
    assert head[2:6] == "BOLI" and float(head[25:31]) == 123.0   # ELEV from Open-Meteo
    assert (out / "_source.json").is_file()
    # Extending the range fetches only the new year.
    fc2 = FakeClient()
    rc = om.generate(CELLS, date(2015, 1, 1), date(2017, 12, 31), out, cache,
                     client=fc2, today=date(2026, 11, 30))
    assert rc == 0 and [(c[1], c[2]) for c in fc2.calls] == [(date(2017, 1, 1), date(2017, 12, 31))]
    # Fully cached: offline works and makes no calls.
    assert om.generate(CELLS, date(2015, 1, 1), date(2017, 12, 31), out, cache,
                       client=FakeClient(), offline=True, today=date(2026, 11, 30)) == 0


def test_incomplete_year_not_cached_and_missing_stops(tmp_path):
    today = date(2026, 1, 3)
    fc = FakeClient(null_after=date(2025, 12, 28))   # archive lag: last days still null
    rc = om.generate(CELLS, date(2025, 1, 1), date(2025, 12, 31), tmp_path / "w",
                     tmp_path / "c", client=fc, today=today)
    assert rc == 2 and not (tmp_path / "w").exists()
    assert not list((tmp_path / "c").glob("*.npz"))     # incomplete year never cached
    rc = om.generate(CELLS, date(2025, 1, 1), date(2025, 12, 31), tmp_path / "w",
                     tmp_path / "c", client=FakeClient(null_after=date(2025, 12, 28)),
                     today=today, allow_missing=True)
    assert rc == 0
    assert read_wth_data(tmp_path / "w" / "5535317.WTH")["RAIN"].iloc[-1] == -99.0


def test_budget_guard(tmp_path):
    fc = FakeClient()
    rc = om.generate(CELLS, date(1995, 1, 1), date(2025, 12, 31), tmp_path / "w",
                     tmp_path / "c", client=fc, budget=100, today=date(2026, 11, 30))
    assert rc == 3 and fc.calls == []
