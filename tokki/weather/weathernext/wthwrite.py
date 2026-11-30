"""Write a DSSAT fixed-width daily weather file (.WTH) for a WeatherNext site.

Site format: `*WEATHER` header, 7-wide ELEV, a WIND column, file name
`<WSTA><YY>01.WTH`. The gridded per-cell format is tokki.weather.wth.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..wth import compute_tav_amp  # noqa: F401  (shared; re-exported for callers)

MISSING = -99.0
DATA_COLS = ["SRAD", "TMAX", "TMIN", "RAIN", "WIND"]


def _yyyyddd(d) -> str:
    """Modern DSSAT date column: 4-digit year + 3-digit day-of-year (YYYYDDD)."""
    d = pd.Timestamp(d)
    return f"{d.year:04d}{d.day_of_year:03d}"


def wth_filename(wsta: str, year: int) -> str:
    return f"{wsta}{year % 100:02d}01.WTH"


def _fmt(v) -> str:
    return f"{MISSING:6.1f}" if v is None or (isinstance(v, float) and np.isnan(v)) \
        else f"{float(v):6.1f}"


def render_wth(daily: pd.DataFrame, *, name: str, insi: str, lat: float, lon: float,
               elev: float | None, refht: float = 2.0, wndht: float = 10.0) -> str:
    """Return the full text of a DSSAT .WTH file for a daily frame.

    `daily` must have columns: date, SRAD, TMAX, TMIN, RAIN, WIND, sorted and
    gap-free (see splice.splice).
    """
    tav, amp = compute_tav_amp(daily)
    elev_v = MISSING if elev is None else float(elev)

    lines = [f"*WEATHER DATA : {name}  LAT {lat:.4f}  LON {lon:.4f}", ""]
    # ELEV is 7-wide so 4-digit elevations keep a separating space from LONG.
    lines.append("@ INSI      LAT     LONG   ELEV   TAV   AMP REFHT WNDHT")
    lines.append(
        f"  {insi:<4}{lat:9.3f}{lon:9.3f}{elev_v:7.1f}"
        f"{tav:6.1f}{amp:6.1f}{refht:6.1f}{wndht:6.1f}"
    )
    # Date field is 7 wide (YYYYDDD), so the header token is "@  DATE".
    lines.append("@  DATE" + "".join(f"{c:>6}" for c in DATA_COLS))
    for _, r in daily.iterrows():
        lines.append(_yyyyddd(r["date"]) + "".join(_fmt(r[c]) for c in DATA_COLS))
    return "\n".join(lines) + "\n"


def write_wth(daily: pd.DataFrame, out_dir, *, wsta: str, year: int, **kwargs) -> Path:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / wth_filename(wsta, year)
    path.write_text(render_wth(daily, insi=wsta, **kwargs))
    return path
