"""Offline tests for the NASA POWER gridded generator (no network).

Run: .venv/bin/python -m pytest tests/weather -q
"""
from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from tokki.weather import cells as cellmod
from tokki.weather import nasapower as npw
from tokki.weather import power
from tokki.weather.legacy_cache import convert
from tokki.weather.wth import read_wth_data, render_cell_wth


def _cells(rows):
    return pd.DataFrame(rows, columns=["cell5m", "x", "y"])


def test_cell5m_roundtrip():
    c5 = 5565561
    x, y = cellmod.centre(c5)
    assert cellmod.cell5m(x, y) == c5
    assert (round(x, 4), round(y, 4)) == (-63.2083, -17.375)


def test_two_grids():
    # TMAX/TMIN/RAIN snap to MERRA-2 (0.5 x 0.625); SRAD to the 1-deg cell centre.
    x, y = -97.4583, 25.875
    assert npw.grid_point("TMAX", x, y) == (26.0, -97.5)
    assert npw.grid_point("RAIN", x, y) == (26.0, -97.5)
    assert npw.grid_point("SRAD", x, y) == (25.5, -97.5)
    # A longitude where the grids disagree: SRAD must NOT be looked up at 0.625 multiples.
    assert npw.grid_point("TMAX", -63.2083, -17.375)[1] == -63.125
    assert npw.grid_point("SRAD", -63.2083, -17.375) == (-17.5, -63.5)


def test_srad_tiles_anchored_on_srad_points():
    # The 2026 US run anchored SRAD tiles on MERRA-2 points (lat >= 26), so the
    # SRAD point at 25.5 fell outside every tile and four Texas cells got no SRAD.
    g = power.PowerGrid(_cells([(3323070, -97.4583, 25.875)]), date(2001, 1, 1), date(2001, 12, 31))
    assert g.origin["TMAX"][0] == 26
    assert g.origin["SRAD"][0] == 25
    tiles = {(j[2], j[0]) for j in g.missing_jobs()}
    assert ("SRAD", (25, -98)) in tiles


def _write_tile(path, pts, ndays, base):
    lat = np.array([p[0] for p in pts], dtype=float)
    lon = np.array([p[1] for p in pts], dtype=float)
    vals = (base + np.arange(len(pts))[:, None] + np.zeros((1, ndays))).astype(np.float32)
    np.savez_compressed(path, vals=vals, lat=lat, lon=lon)


def test_cache_is_coordinate_keyed_and_any_tile_name(tmp_path):
    cells = _cells([(1, -97.4583, 25.875), (2, -63.2083, -17.375)])
    g = power.PowerGrid(cells, date(2000, 1, 1), date(2000, 12, 31))  # leap year
    for p in power.PARAMS:
        pts = g.points[p]
        # extra unrelated point first + odd tile names: lookup must go by coordinate
        _write_tile(tmp_path / f"99_99_2000_{p}.npz", [(0.0, 0.0)] + pts, 366, 10.0)
    np.savez_compressed(tmp_path / "1_1_2000_TMAX.npz", idx=np.array([0]),
                        vals=np.zeros((1, 366), np.float32))  # legacy -> skipped
    st = g.load_cache(tmp_path)
    assert st["legacy_skipped"] <= 1
    assert g.missing_jobs() == []
    for p in power.PARAMS:
        assert not np.isnan(g.values[p]).any()
        assert g.values[p][0, 0] == 11.0  # first real point is row 1 of the file


def test_partial_date_range_slices_year(tmp_path):
    cells = _cells([(1, 10.04, 20.04)])
    g = power.PowerGrid(cells, date(2001, 3, 1), date(2002, 1, 31))
    for p in power.PARAMS:
        for yr in (2001, 2002):
            lat, lon = zip(*g.points[p])
            vals = np.arange(365, dtype=np.float32)[None, :]
            np.savez_compressed(tmp_path / f"0_0_{yr}_{p}.npz", vals=vals,
                                lat=np.array(lat), lon=np.array(lon))
    g.load_cache(tmp_path)
    v = g.values["TMAX"][0]
    assert len(v) == len(g.dates) == 306 + 31
    assert v[0] == 59          # 1 March 2001 = day-of-year 60 -> index 59
    assert v[306] == 0         # 1 January 2002


def test_fill_short_gaps():
    a = np.array([[1, np.nan, 3, np.nan, np.nan, np.nan, 7, np.nan]], dtype=np.float32)
    n = power.fill_short_gaps(a, 2)
    assert n == 1
    assert a[0, 1] == 2 and np.isnan(a[0, 3]) and np.isnan(a[0, 7])  # long and edge gaps kept


def test_render_cell_wth_layout():
    dates = pd.date_range("2016-02-28", periods=3, freq="D")
    f = np.array([1.0, np.nan, 3.04], dtype=np.float32)
    txt = render_cell_wth(5565561, -63.2083, -17.375, dates, f, f + 20, f + 10, f,
                          insi="BOLI", elev=350.0)
    lines = txt.splitlines()
    assert lines[0] == "$WEATHER DATA : CELL5M 5565561  LAT -17.3750  LON -63.2083"
    assert lines[2].startswith("  BOLI   -17.375  -63.208 350.0")
    assert lines[3] == "@  DATE  SRAD  TMAX  TMIN  RAIN"
    assert lines[4] == "2016059   1.0  21.0  11.0   1.0"
    assert lines[5] == "2016060 -99.0 -99.0 -99.0 -99.0"
    assert lines[6] == "2016061   3.0  23.0  13.0   3.0"


def test_generate_offline_end_to_end(tmp_path):
    cells = _cells([(5565561, -63.2083, -17.375)])
    g = power.PowerGrid(cells, date(2015, 1, 1), date(2015, 12, 31))
    cache = tmp_path / "cache"
    cache.mkdir()
    for p in power.PARAMS:
        _write_tile(cache / f"-18_-64_2015_{p}.npz", g.points[p], 365, 20.0)
    out = tmp_path / "out"
    rc = power.generate(cells, date(2015, 1, 1), date(2015, 12, 31), out, cache,
                        insi="BOLI", offline=True)
    assert rc == 0
    df = read_wth_data(out / "5565561.WTH")
    assert len(df) == 365 and (df.SRAD == 20.0).all()
    # missing data -> exit 2, nothing written
    rc = power.generate(cells, date(2014, 1, 1), date(2015, 12, 31), tmp_path / "o2", cache,
                        offline=True)
    assert rc == 2 and not (tmp_path / "o2").exists()


def test_legacy_convert_decodes_indices(tmp_path):
    cells = _cells([(1, -97.4583, 25.875), (2, -96.0, 26.4)])
    m = sorted({npw.merra2_point(x, y) for x, y in zip(cells.x, cells.y)})
    s = sorted({npw.srad_point(x, y) for x, y in zip(cells.x, cells.y)})
    reg, srd, dst = tmp_path / "reg", tmp_path / "srad", tmp_path / "dst"
    reg.mkdir(); srd.mkdir()
    np.savez_compressed(reg / "25_-98_1999_TMAX.npz", idx=np.array([1]),
                        vals=np.full((1, 365), 5, np.float32))
    np.savez_compressed(reg / "25_-98_1999_SRAD.npz", idx=np.array([0]),
                        vals=np.zeros((1, 365), np.float32))
    np.savez_compressed(srd / "25_-98_1999.npz", idx=np.array([0]),
                        vals=np.full((1, 365), 7, np.float32))
    res = convert(cells, dst, reg, srd, expect=(len(m), len(s)))
    assert res["merra2"] == 1 and res["srad"] == 1 and res["skipped_bad_srad"] == 1
    z = np.load(dst / "25_-98_1999_TMAX.npz")
    assert (z["lat"][0], z["lon"][0]) == m[1]
    z = np.load(dst / "25_-98_1999_SRAD.npz")
    assert (z["lat"][0], z["lon"][0]) == s[0] and z["vals"][0, 0] == 7
    with pytest.raises(ValueError):
        convert(cells, tmp_path / "x", reg, srd, expect=(99, 99))
