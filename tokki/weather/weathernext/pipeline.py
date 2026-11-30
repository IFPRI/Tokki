"""Orchestrate fetch -> aggregate -> SRAD -> splice -> write for each site."""
from __future__ import annotations

from datetime import timedelta

import numpy as np
import pandas as pd

from datetime import date

from . import aggregate, c3s, fetch, nasapower, splice as splice_mod, srad, wthwrite
from .config import Config, Site


def _append_seasonal(cfg: Config, site: Site, daily: pd.DataFrame) -> tuple[pd.DataFrame, int]:
    """Extend `daily` past the WeatherNext horizon with the C3S seasonal tier
    (deterministic ensemble mean; SRAD from C3S). Returns (daily, n_seasonal_days).
    On any CDS failure the WeatherNext record is returned unchanged."""
    scfg = cfg.seasonal
    if not scfg.get("enabled"):
        return daily, 0

    wn_last = daily["date"].max()
    seas_start = wn_last + timedelta(days=1)
    end = scfg.get("end")
    seas_end = date.fromisoformat(end) if end else None
    if seas_end is None or seas_end <= seas_start:
        return daily, 0

    init_v = scfg.get("init")
    init = date.fromisoformat(init_v) if init_v else c3s.latest_init(cfg.as_of)
    try:
        seas_d = c3s.fetch_seasonal(site.lat, site.lon, init, seas_start, seas_end, scfg)
        seas_d = _trim_incomplete_ends(seas_d)
        seas_d = seas_d[seas_d["date"] > wn_last].reset_index(drop=True)
        if seas_d.empty:
            return daily, 0
        return splice_mod.append_tier(daily, seas_d, "seasonal"), len(seas_d)
    except Exception as e:
        print(f"  [WARN {site.name}: C3S seasonal tier skipped ({e})]")
        return daily, 0


def _compute_srad(cfg: Config, site: Site, daily: pd.DataFrame) -> tuple[np.ndarray, int]:
    """SRAD per day: NASA POWER where available, else a temperature-based estimate.

    Returns (srad_array, n_days_from_power). When method != 'nasa_power' the
    temperature method is used for all days and n_from_power is 0.
    """
    scfg = cfg.srad
    method = str(scfg.get("method", "hargreaves")).lower()
    base_method = scfg.get("fallback", "hargreaves") if method == "nasa_power" else method
    if str(base_method).lower() == "nasa_power":
        base_method = "hargreaves"  # guard against a nonsensical fallback

    doy = pd.to_datetime(daily["date"]).dt.dayofyear.to_numpy()
    base = srad.estimate_srad(site.lat, doy, daily["TMAX"].to_numpy(),
                              daily["TMIN"].to_numpy(),
                              {**scfg, "method": base_method})
    if method != "nasa_power":
        return base, 0

    dates = list(daily["date"])
    npar = scfg.get("nasa_power") or {}
    try:
        power = nasapower.fetch_srad(
            site.lat, site.lon, dates[0], dates[-1],
            parameter=npar.get("parameter", "ALLSKY_SFC_SW_DWN"),
            community=npar.get("community", "AG"))
        return nasapower.apply_override(dates, base, power)
    except Exception as e:  # network/API failure -> estimate everywhere
        print(f"  [WARN {site.name}: NASA POWER unavailable ({e}); "
              f"using {base_method} estimate for all days]")
        return base, 0


def _daily(df6h, lon: float) -> pd.DataFrame:
    offset = aggregate.solar_offset_hours(lon)
    return aggregate.to_daily(df6h, offset_hours=offset)


def _trim_incomplete_ends(daily: pd.DataFrame) -> pd.DataFrame:
    """Drop leading/trailing partial days (edge effect of the local-day offset
    and query window). A 1-sample day has TMAX==TMIN and would yield SRAD=0,
    which DSSAT cannot use. Interior days are kept so continuity is preserved."""
    full = np.where(daily["complete"].to_numpy())[0]
    if len(full) == 0:
        return daily
    return daily.iloc[full[0]:full[-1] + 1].reset_index(drop=True)


def run_site(client, cfg: Config, site: Site) -> dict:
    as_of = cfg.as_of
    fc_end = as_of + timedelta(days=cfg.horizon_days)

    # Resolve the grid cell once (cheap), then reuse its centre for all queries.
    latest_day = fetch.latest_partition_day(client, cfg, as_of)
    glon, glat = fetch.nearest_cell(client, cfg, site.lat, site.lon, latest_day)

    # Fetch the forecast first so history can be extended right up to the
    # forecast's first covered day. The latest init's shortest lead (6h) can land
    # the forecast's start a day past `as_of`, so anchoring the boundary on the
    # forecast (not on as_of) guarantees a gap-free join.
    init = fetch.latest_init_time(client, cfg, latest_day)
    fc6 = fetch.forecast(client, cfg, glon, glat, init, fc_end)
    fc_d = _daily(fc6, site.lon)
    hist_end = fc_d["date"].min() if not fc_d.empty else as_of

    # Pad the fetch one day earlier so season_start is a *complete* local day
    # (the local-solar-day offset pulls samples from the preceding UTC day), then
    # drop the padding day.
    hist_start = cfg.season_start - timedelta(days=1)
    hist6 = fetch.history(client, cfg, glon, glat, hist_start, hist_end)
    hist_d = _daily(hist6, site.lon)
    hist_d = hist_d[hist_d["date"] >= cfg.season_start].reset_index(drop=True)
    daily = splice_mod.splice(hist_d, fc_d)
    daily = _trim_incomplete_ends(daily)

    # SRAD: NASA POWER observations where available, temperature-estimate fallback
    # for the recent/forecast tail (WeatherNext 2 has no radiation variable).
    srad_arr, n_power = _compute_srad(cfg, site, daily)
    daily["SRAD"] = srad_arr

    # Optional C3S seasonal tier extends past the WeatherNext horizon (SRAD from C3S).
    daily, n_seasonal = _append_seasonal(cfg, site, daily)

    path = wthwrite.write_wth(
        daily, cfg.output_dir, wsta=site.wsta, year=cfg.season_start.year,
        name=site.name, lat=site.lat, lon=site.lon, elev=site.elev)

    incomplete = int((~daily["complete"]).sum())
    return {
        "site": site.name,
        "file": str(path),
        "cell": (round(glat, 3), round(glon, 3)),
        "days": len(daily),
        "first": daily["date"].iloc[0],
        "last": daily["date"].iloc[-1],
        "seam": splice_mod.seam_date(daily),
        "forecast_init": init,
        "incomplete_days": incomplete,
        "srad_power_days": n_power,
        "srad_estimated_days": len(daily) - n_power - n_seasonal,
        "seasonal_days": n_seasonal,
    }


def run(client, cfg: Config) -> list[dict]:
    return [run_site(client, cfg, site) for site in cfg.sites]
