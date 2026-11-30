"""Estimate daily solar radiation (SRAD) from the daily temperature range.

WeatherNext 2 carries no shortwave-radiation variable, so SRAD is derived from
extraterrestrial radiation (a function of latitude and day-of-year, FAO-56) scaled
by the diurnal temperature range via Hargreaves or Bristow-Campbell.
"""
from __future__ import annotations

import numpy as np

GSC = 0.0820  # solar constant, MJ m^-2 min^-1


def extraterrestrial_radiation(lat_deg: float, doy) -> np.ndarray:
    """Ra in MJ m^-2 day^-1 for a latitude and array of day-of-year (FAO-56 eq. 21)."""
    doy = np.asarray(doy, dtype=float)
    phi = np.radians(lat_deg)
    dr = 1.0 + 0.033 * np.cos(2.0 * np.pi * doy / 365.0)
    decl = 0.409 * np.sin(2.0 * np.pi * doy / 365.0 - 1.39)
    x = np.clip(-np.tan(phi) * np.tan(decl), -1.0, 1.0)  # polar day/night safe
    ws = np.arccos(x)
    ra = (24.0 * 60.0 / np.pi) * GSC * dr * (
        ws * np.sin(phi) * np.sin(decl) + np.cos(phi) * np.cos(decl) * np.sin(ws)
    )
    return np.maximum(ra, 0.0)


def estimate_srad(lat_deg: float, doy, tmax, tmin, cfg: dict | None = None) -> np.ndarray:
    """Return SRAD (MJ m^-2 day^-1), clipped to [0, Ra]."""
    cfg = cfg or {}
    method = str(cfg.get("method", "hargreaves")).lower()
    tmax = np.asarray(tmax, dtype=float)
    tmin = np.asarray(tmin, dtype=float)
    dt = np.clip(tmax - tmin, 0.0, None)
    ra = extraterrestrial_radiation(lat_deg, doy)

    if method == "bristow_campbell":
        bc = cfg.get("bristow_campbell", {}) or {}
        A = float(bc.get("A", 0.75))
        B = float(bc.get("B", 0.10))
        C = float(bc.get("C", 2.0))
        rs = A * (1.0 - np.exp(-B * np.power(dt, C))) * ra
    elif method == "hargreaves":
        krs = float(cfg.get("hargreaves_krs", 0.16))
        rs = krs * np.sqrt(dt) * ra
    else:
        raise ValueError(f"unknown srad.method: {method!r}")

    return np.clip(rs, 0.0, ra)
