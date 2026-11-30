"""DSSAT .WTH helpers shared by every Tokki weather source.

`render_cell_wth` writes the Tokki gridded format (one file per cell5m, named
`{cell5m}.WTH`, columns DATE SRAD TMAX TMIN RAIN, `$WEATHER` header) that the
engine reads. It reproduces the files written by the 2026 US/Brazil generators
byte for byte. The WeatherNext site format (with WIND, `<WSTA><YY>01.WTH`) lives
in tokki.weather.weathernext.wthwrite and reuses `compute_tav_amp` from here.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

MISSING = -99.0


def compute_tav_amp(daily: pd.DataFrame) -> tuple[float, float]:
    """TAV = mean air temperature; AMP = half the range of monthly means.

    Computed from whatever span is available (columns date, TMAX, TMIN). For a
    partial season these approximate the long-term values DSSAT expects.
    """
    tmean = (daily["TMAX"] + daily["TMIN"]) / 2.0
    month = pd.to_datetime(daily["date"]).dt.month
    monthly = tmean.groupby(month).mean()
    tav = float(tmean.mean())
    amp = float((monthly.max() - monthly.min()) / 2.0) if len(monthly) > 1 else 0.0
    return round(tav, 1), round(amp, 1)


def date_column(dates: pd.DatetimeIndex) -> np.ndarray:
    """YYYYDDD strings (modern DSSAT 7-character date)."""
    dates = pd.DatetimeIndex(dates)
    return np.array([f"{y:04d}{j:03d}" for y, j in zip(dates.year, dates.day_of_year)])


def _col(a: np.ndarray) -> np.ndarray:
    return np.char.mod("%6.1f", np.where(np.isnan(a), MISSING, a))


def render_cell_wth(cell5m: int, x: float, y: float, dates: pd.DatetimeIndex,
                    srad, tmax, tmin, rain, *, insi: str = "WSTA",
                    elev: float = MISSING, datecol: np.ndarray | None = None) -> str:
    """Full text of a Tokki cell .WTH. NaN is written as -99.0.

    Arrays are formatted as given; the gridded generator keeps float32 so that
    rounding (and TAV/AMP) match the historical files exactly.
    """
    tmax = np.asarray(tmax)
    tmin = np.asarray(tmin)
    if np.all(np.isnan(tmax)):
        tav, amp = MISSING, 0.0
    else:
        tav, amp = compute_tav_amp(pd.DataFrame({"date": dates, "TMAX": tmax, "TMIN": tmin}))
    dc = date_column(dates) if datecol is None else datecol
    body = np.char.add(np.char.add(np.char.add(np.char.add(
        dc, _col(np.asarray(srad))), _col(tmax)), _col(tmin)), _col(np.asarray(rain)))
    return (f"$WEATHER DATA : CELL5M {cell5m}  LAT {y:.4f}  LON {x:.4f}\n"
            "@ INSI      LAT     LONG  ELEV   TAV   AMP REFHT WNDHT\n"
            f"  {insi:<4}{y:10.3f}{x:9.3f}{elev:6.1f}{tav:6.1f}{amp:6.1f}{2.0:6.1f}{2.0:6.1f}\n"
            "@  DATE  SRAD  TMAX  TMIN  RAIN\n" + "\n".join(body) + "\n")


def read_header_meta(path: str | Path) -> tuple[str, float] | None:
    """(INSI, ELEV) from an existing .WTH station line, or None if unreadable.

    Fixed-width columns (values can touch, so .split() is unsafe): INSI = [2:6],
    ELEV = [25:31] in the Tokki layout.
    """
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return None
    for i, line in enumerate(lines[:-1]):
        if line.lstrip().startswith("@ INSI"):
            s = lines[i + 1]
            try:
                elev = float(s[25:31])
            except ValueError:
                elev = MISSING
            return (s[2:6].strip() or "WSTA"), elev
    return None


def read_wth_data(path: str | Path) -> pd.DataFrame:
    """Parse the daily rows of a .WTH (any column layout with an `@  DATE` header)."""
    lines = Path(path).read_text().splitlines()
    hdr = next(i for i, l in enumerate(lines) if l.startswith("@  DATE") or l.startswith("@DATE"))
    cols = lines[hdr].lstrip("@").split()
    rows = [l.split() for l in lines[hdr + 1:] if l.strip()]
    df = pd.DataFrame(rows, columns=cols)
    for c in cols[1:]:
        df[c] = df[c].astype(float)
    return df
