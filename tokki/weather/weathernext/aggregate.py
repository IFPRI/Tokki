"""Aggregate 6-hourly WeatherNext 2 point data to DSSAT daily variables.

Caveat: with only four samples per day the diurnal cycle is under-resolved, so
daily TMAX is biased low and TMIN biased high relative to a true hourly record.
This is inherent to the 6-hourly product and is documented in the README.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

K_TO_C = 273.15
MS_TO_KM_PER_DAY = 86.4  # m/s -> km/day
M_TO_MM = 1000.0


def solar_offset_hours(lon: float) -> float:
    """Approximate local-solar-time offset from UTC for a longitude."""
    return round(lon / 15.0)


def to_daily(df: pd.DataFrame, offset_hours: float = 0.0,
             min_samples: int = 4) -> pd.DataFrame:
    """Collapse a 6-hourly frame to one row per (offset-shifted) calendar day.

    Parameters
    ----------
    df : columns valid_time (UTC, tz-aware), t2m (K), precip (m/6h), u10, v10 (m/s)
    offset_hours : shift applied before grouping to approximate local day
                   (e.g. from :func:`solar_offset_hours`). 0 = UTC days.
    min_samples : days with fewer samples are flagged complete=False.

    Returns columns: date, TMAX, TMIN, RAIN, WIND, n, complete.
    """
    if df.empty:
        return pd.DataFrame(
            columns=["date", "TMAX", "TMIN", "RAIN", "WIND", "n", "complete"])

    d = df.copy()
    shifted = d["valid_time"] + pd.to_timedelta(offset_hours, unit="h")
    d["date"] = shifted.dt.date
    d["wspd"] = np.sqrt(d["u10"].astype(float) ** 2 + d["v10"].astype(float) ** 2)

    g = d.groupby("date")
    out = pd.DataFrame({
        "TMAX": g["t2m"].max() - K_TO_C,
        "TMIN": g["t2m"].min() - K_TO_C,
        "RAIN": g["precip"].sum() * M_TO_MM,
        "WIND": g["wspd"].mean() * MS_TO_KM_PER_DAY,
        "n": g.size(),
    }).reset_index()
    out["complete"] = out["n"] >= min_samples
    # Precipitation can be a tiny negative due to model noise; clamp at 0.
    out["RAIN"] = out["RAIN"].clip(lower=0.0)
    return out.sort_values("date").reset_index(drop=True)
