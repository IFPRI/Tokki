"""Observed daily solar radiation from NASA POWER for the WeatherNext pipeline.

The POWER client itself is shared with the gridded generator and lives in
tokki.weather.nasapower; this module re-exports what the pipeline uses and adds
the estimate-override merge. POWER lags real time by a few days and has no future
data, so the recent tail and the forecast window keep the temperature-based
estimate (done in pipeline). Units: MJ/m2/day (ALLSKY_SFC_SW_DWN, AG community).
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..nasapower import (BASE, FILL, WEATHER_PARAMS, fetch_srad,  # noqa: F401
                         fetch_weather, parse)


def apply_override(dates, base_srad, power: pd.Series):
    """Overlay POWER values onto a fallback estimate.

    Returns (srad_array, n_from_power). `base_srad` is the per-date estimate;
    a POWER value replaces it wherever available and non-negative.
    """
    out = np.asarray(base_srad, dtype=float).copy()
    n = 0
    for i, d in enumerate(dates):
        v = power.get(d)
        if v is not None and np.isfinite(v) and v >= 0:
            out[i] = float(v)
            n += 1
    return out, n
