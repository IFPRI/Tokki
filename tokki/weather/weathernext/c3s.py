"""C3S seasonal-forecast tier (Copernicus CDS) -> daily point series.

Extends the record beyond WeatherNext's 15-day horizon with ECMWF SEAS5
(dataset `seasonal-original-single-levels`), delivered as a deterministic
ENSEMBLE MEAN. Coarse (~1 deg) and inherently probabilistic — a seasonal outlook,
not daily truth (see README caveats). SRAD comes from C3S here (WeatherNext has none).

The seasonal archive stores INSTANTANEOUS fields (2m temperature, 10m wind) at
6-hourly steps but ACCUMULATED fields (total precipitation, surface solar radiation)
only at 24-hourly steps, and mixing the two step sets in one request drops the
accumulations. So two retrievals are made and combined:
  * 6-hourly t2m/u10/v10  -> daily TMAX/TMIN/WIND
  * 24-hourly tp/ssrd (running totals) -> de-accumulated daily RAIN/SRAD
Everything is aggregated on UTC days (accumulation boundaries are 00Z). Requires
~/.cdsapirc and a one-time licence acceptance. CDS retrievals are slow (~20-40 min).
"""
from __future__ import annotations

import os
import tempfile
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

K_TO_C = 273.15
MS_TO_KM_PER_DAY = 86.4
M_TO_MM = 1000.0
J_TO_MJ = 1e6

# Short-name candidates in the returned netCDF (CDS renames long names).
_VAR_CANDS = {
    "t2m":  ["t2m", "2t"],
    "u10":  ["u10", "10u"],
    "v10":  ["v10", "10v"],
    "tp":   ["tp", "total_precipitation"],
    "ssrd": ["ssrd", "surface_solar_radiation_downwards"],
}


def latest_init(as_of: date, release_day: int = 8) -> date:
    """Latest monthly seasonal init (the 1st) available on/before as_of.
    C3S releases each month's forecast ~the 6th; a small margin is used."""
    if as_of.day > release_day:
        return date(as_of.year, as_of.month, 1)
    m, y = as_of.month - 1, as_of.year
    if m == 0:
        m, y = 12, y - 1
    return date(y, m, 1)


def _hours(init: date, d: date) -> int:
    return int((datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
                - datetime(init.year, init.month, init.day, tzinfo=timezone.utc))
               .total_seconds() // 3600)


def _leads(init: date, start: date, end: date, step: int) -> list[str]:
    """Lead hours at `step` spacing covering [start, end], plus one day past `end`
    (so a 24-h accumulation has its closing boundary)."""
    h0 = max(step, _hours(init, start))
    h1 = _hours(init, end) + 24
    return [str(h) for h in range(h0, h1 + 1, step)]


def _pick(ds, key):
    for name in _VAR_CANDS[key]:
        if name in ds.data_vars:
            return name
    return None


def _retrieve_point(scfg, variables, leadtimes, lat, lon) -> "pd.DataFrame":
    """Retrieve `variables` at `leadtimes`, ensemble-mean, nearest point; return a
    DataFrame with valid_time plus one column per requested short-name present."""
    import cdsapi
    import xarray as xr

    request = {
        "originating_centre": scfg.get("originating_centre", "ecmwf"),
        "system": str(scfg.get("system", "51")),
        "variable": variables,
        "year": scfg["_init_year"], "month": scfg["_init_month"], "day": "01",
        "leadtime_hour": leadtimes,
        "data_format": scfg.get("data_format", "netcdf"),
        "area": scfg["_area"],
    }
    fd, path = tempfile.mkstemp(suffix=".nc")
    os.close(fd)
    try:
        cdsapi.Client().retrieve(
            scfg.get("dataset", "seasonal-original-single-levels"), request, path)
        ds = xr.open_dataset(path)
    finally:
        if os.path.exists(path):
            os.remove(path)

    if "number" in ds.dims:
        ds = ds.mean("number", keep_attrs=True)
    latname = "latitude" if "latitude" in ds.coords else "lat"
    lonname = "longitude" if "longitude" in ds.coords else "lon"
    qlon = lon % 360 if float(ds[lonname].max()) > 180 else lon
    ds = ds.sel({latname: lat, lonname: qlon}, method="nearest")

    times = pd.to_datetime(np.atleast_1d(ds["valid_time"].values), utc=True)
    out = {"valid_time": times}
    for key in _VAR_CANDS:
        name = _pick(ds, key)
        if name is not None:
            out[key] = np.asarray(ds[name].squeeze().values, dtype=float).ravel()
    ds.close()
    return pd.DataFrame(out).sort_values("valid_time").reset_index(drop=True)


def _daily_instant(df: "pd.DataFrame") -> "pd.DataFrame":
    """6-hourly t2m/u10/v10 -> daily TMAX/TMIN/WIND on UTC days."""
    d = df.copy()
    d["date"] = d["valid_time"].dt.date
    d["wspd"] = np.sqrt(d.get("u10", 0.0) ** 2 + d.get("v10", 0.0) ** 2)
    g = d.groupby("date")
    return pd.DataFrame({
        "TMAX": g["t2m"].max() - K_TO_C,
        "TMIN": g["t2m"].min() - K_TO_C,
        "WIND": g["wspd"].mean() * MS_TO_KM_PER_DAY,
        "n": g.size(),
    }).reset_index()


def _daily_accum(df: "pd.DataFrame") -> "pd.DataFrame":
    """24-hourly accumulated tp/ssrd (running totals from forecast start) ->
    de-accumulated daily RAIN (mm) and SRAD (MJ/m^2). The increment ending at a
    00Z boundary belongs to the preceding calendar day."""
    d = df.sort_values("valid_time").reset_index(drop=True)
    rain = d["tp"].diff() * M_TO_MM
    srad = d["ssrd"].diff() / J_TO_MJ
    day = (d["valid_time"] - pd.Timedelta(days=1)).dt.date
    out = pd.DataFrame({"date": day, "RAIN": rain.clip(lower=0.0),
                        "SRAD": srad.clip(lower=0.0)})
    return out.dropna(subset=["RAIN", "SRAD"]).reset_index(drop=True)


def fetch_seasonal(lat: float, lon: float, init: date, start: date, end: date,
                   scfg: dict) -> "pd.DataFrame":
    """Return a daily DataFrame (date, TMAX, TMIN, RAIN, WIND, SRAD, n, complete)
    for [start, end] from the seasonal ensemble mean. Two CDS retrievals."""
    v = scfg.get("vars", {})
    pad = float(scfg.get("area_pad", 1.0))
    scfg = {**scfg,
            "_init_year": str(init.year), "_init_month": f"{init.month:02d}",
            "_area": [lat + pad, lon - pad, lat - pad, lon + pad]}  # N,W,S,E

    inst = _retrieve_point(
        scfg,
        [v.get("t2m", "2m_temperature"),
         v.get("u10", "10m_u_component_of_wind"),
         v.get("v10", "10m_v_component_of_wind")],
        _leads(init, start, end, 6), lat, lon)
    accum = _retrieve_point(
        scfg,
        [v.get("precip", "total_precipitation"),
         v.get("ssrd", "surface_solar_radiation_downwards")],
        _leads(init, start, end, 24), lat, lon)

    if "t2m" not in inst or "tp" not in accum or "ssrd" not in accum:
        raise ValueError(
            f"seasonal retrieval missing variables (inst={list(inst.columns)}, "
            f"accum={list(accum.columns)})")

    daily = _daily_instant(inst).merge(_daily_accum(accum), on="date", how="inner")
    daily["complete"] = daily["n"] >= 4
    return daily.sort_values("date").reset_index(drop=True)
