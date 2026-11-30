"""Shared NASA POWER client: endpoints, parameters, the two native grids, HTTP.

Used by the gridded generator (tokki.weather.power, REGIONAL endpoint) and by the
WeatherNext pipeline (tokki.weather.weathernext, POINT endpoint for observed SRAD).
All values are in DSSAT units for the AG community: MJ/m2/day, degC, degC, mm/day.

THE GRID GOTCHA
---------------
POWER does not serve every parameter on the same grid:

* T2M_MAX / T2M_MIN / PRECTOTCORR  -> MERRA-2 grid, 0.5 deg lat x 0.625 deg lon,
  points at multiples of 0.5 / 0.625.
* ALLSKY_SFC_SW_DWN (SRAD)          -> 1 x 1 deg grid, points at k + 0.5.

A regional response for SRAD therefore has different coordinates than one for
TMAX. Only about one SRAD longitude in eight coincides with a 0.625 multiple, so
looking SRAD up by its MERRA-2 point silently drops most of it (SRAD = -99). Every
lookup in this package goes through :func:`grid_point`, which picks the grid by
parameter. The POINT endpoint does this internally and is not affected.
"""
from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date

import pandas as pd

BASE_POINT = "https://power.larc.nasa.gov/api/temporal/daily/point"
BASE_REGIONAL = "https://power.larc.nasa.gov/api/temporal/daily/regional"
BASE = BASE_POINT  # backwards-compatible name used by the old wn2dssat module
FILL = -999.0      # POWER missing-value sentinel

# DSSAT column -> POWER parameter.
WEATHER_PARAMS = {
    "SRAD": "ALLSKY_SFC_SW_DWN",
    "TMAX": "T2M_MAX",
    "TMIN": "T2M_MIN",
    "RAIN": "PRECTOTCORR",
}

# ---------------------------------------------------------------- grids

MERRA2 = "merra2"   # 0.5 x 0.625 deg
SRAD1 = "srad1deg"  # 1 x 1 deg, centres at k + 0.5
PARAM_GRID = {"SRAD": SRAD1, "TMAX": MERRA2, "TMIN": MERRA2, "RAIN": MERRA2}


def merra2_point(x: float, y: float) -> tuple[float, float]:
    """(lat, lon) of the MERRA-2 grid point nearest (x=lon, y=lat)."""
    return (round(round(y / 0.5) * 0.5, 3), round(round(x / 0.625) * 0.625, 3))


def srad_point(x: float, y: float) -> tuple[float, float]:
    """(lat, lon) centre of the 1-deg SRAD cell containing (x=lon, y=lat)."""
    return (round(math.floor(y) + 0.5, 3), round(math.floor(x) + 0.5, 3))


def grid_point(param: str, x: float, y: float) -> tuple[float, float]:
    """Grid point serving DSSAT variable `param` (SRAD/TMAX/TMIN/RAIN) at x, y."""
    return srad_point(x, y) if PARAM_GRID[param] == SRAD1 else merra2_point(x, y)


def key(lat: float, lon: float) -> tuple[float, float]:
    """Canonical (lat, lon) key for a coordinate returned by POWER."""
    return (round(float(lat), 3), round(float(lon), 3))


# ---------------------------------------------------------------- HTTP


def get_json(base: str, query: dict, *, timeout: int = 120, retries: int = 3,
             before_request=None) -> dict:
    """GET base?query and decode JSON, retrying with backoff.

    HTTP errors honour a numeric Retry-After header (POWER sends one with 429);
    otherwise the wait doubles per attempt. `before_request` is called before
    every attempt (used for global rate limiting). Re-raises the last error.
    """
    url = f"{base}?{urllib.parse.urlencode(query)}"
    last = None
    for attempt in range(retries):
        if before_request:
            before_request()
        try:
            with urllib.request.urlopen(url, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            last = e
            ra = e.headers.get("Retry-After") if e.headers else None
            wait = float(ra) if ra and ra.isdigit() else min(60, 3 * 2 ** attempt)
        except Exception as e:  # timeouts, connection resets, bad JSON
            last = e
            wait = min(30, 2 ** attempt)
        if attempt < retries - 1:
            time.sleep(wait)
    raise last


# ---------------------------------------------------------------- POINT endpoint


def _to_date(k: str) -> date:
    return date(int(k[:4]), int(k[4:6]), int(k[6:8]))


def parse(payload: dict, parameter: str) -> pd.Series:
    """Pull a {date: value} Series for `parameter`, dropping FILL/None days."""
    raw = payload["properties"]["parameter"][parameter]
    data = {_to_date(k): float(v) for k, v in raw.items()
            if v is not None and float(v) != FILL}
    s = pd.Series(data, dtype=float)
    s.index.name = "date"
    return s


def fetch_srad(lat: float, lon: float, start: date, end: date, *,
               parameter: str = "ALLSKY_SFC_SW_DWN", community: str = "AG",
               timeout: int = 60) -> pd.Series:
    """Observed daily SRAD at one point (POINT endpoint)."""
    payload = get_json(BASE_POINT, {
        "parameters": parameter, "community": community,
        "longitude": lon, "latitude": lat,
        "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"),
        "format": "JSON"}, timeout=timeout)
    return parse(payload, parameter)


def fetch_weather(lat: float, lon: float, start: date, end: date, *,
                  community: str = "AG", timeout: int = 120) -> pd.DataFrame:
    """Daily SRAD/TMAX/TMIN/RAIN at one point from one POINT call.

    Returns columns date, SRAD, TMAX, TMIN, RAIN over [start, end]; rows where any
    variable is missing are dropped. Fine for a handful of sites; for gridded runs
    use tokki.weather.power (regional tiles, cached).
    """
    payload = get_json(BASE_POINT, {
        "parameters": ",".join(WEATHER_PARAMS.values()),
        "community": community, "longitude": lon, "latitude": lat,
        "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"),
        "format": "JSON"}, timeout=timeout)
    cols = {col: parse(payload, param) for col, param in WEATHER_PARAMS.items()}
    df = pd.DataFrame(cols).dropna()
    dates = pd.to_datetime(df.index)
    df = df.reset_index(drop=True)
    df.insert(0, "date", dates)
    return df.sort_values("date").reset_index(drop=True)


# ---------------------------------------------------------------- REGIONAL endpoint


def regional_query(param: str, lat0: float, lat1: float, lon0: float, lon1: float,
                   start: date, end: date, community: str = "AG") -> dict:
    """Query dict for one parameter over a lat/lon box (POWER allows <= 10 deg)."""
    return {"parameters": WEATHER_PARAMS[param], "community": community,
            "latitude-min": lat0, "latitude-max": lat1,
            "longitude-min": lon0, "longitude-max": lon1,
            "start": start.strftime("%Y%m%d"), "end": end.strftime("%Y%m%d"),
            "format": "JSON"}
