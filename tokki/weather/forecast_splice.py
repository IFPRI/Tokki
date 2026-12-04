#!/usr/bin/env python3
"""Spliced observed + forecast weather for in-season runs: one .WTH set per seasonal member.

    python -m tokki.weather.forecast_splice --iso3 bra \\
        --cells data/bra/inputs/unit-information-brazil-mt-pilot.jsonl \\
        --history bra/weather/1995-2025_bra-mzsb --end 2027-04-30 --set 2026-12-04_mt-pilot

Each cell's file is the concatenation of four tiers, in this order, with no gaps or overlaps:

  1. history     the cell's existing .WTH (NASA POWER, the weather the model was calibrated on),
                 up to its last day (31 Dec of the last full year);
  2. POWER       NASA POWER POINT endpoint from there to its last complete day (lags ~4-7 days;
                 interior gaps of <= 3 days, e.g. single missing SRAD days, are interpolated);
  3. WN3         Google WeatherNext 3 ensemble mean (Open-Meteo Ensemble API, model
                 google_weathernext3_ensemble_mean): its archived forecasts bridge POWER's lag
                 (~33 days available), then the forecast runs ~15 days past --as-of;
  4. seasonal    ECMWF EC46 (to day 46) then SEAS5 (to 7 months), Open-Meteo Seasonal API,
                 model ecmwf_seasonal_seamless: control + 50 members, ~36 km.

Seasonal correction (--correct anomaly, default): raw SEAS5/EC46 daily values are not bias-corrected
and run warm over central Brazil (TMAX +3-4 degC vs the POWER climatology in Mato Grosso). Per calendar
month, every member is shifted (TMAX, TMIN, SRAD) or scaled (RAIN) by the same amount so that the
ensemble mean equals the cell's POWER 1995-2025 climatology plus the SEAS5 monthly anomaly (Open-Meteo
monthly temperature_2m/precipitation/shortwave_radiation_anomaly, ensemble mean, relative to ECMWF's
hindcast climatology). Member spread and daily sequences are kept; rain-day frequency is not
corrected (members rain on most days). seasonal_correction.csv lists the offsets. --correct none
keeps the raw values.

Output: DATA/<iso3>/weather/<set>/m00 .. m50/<cell5m>.WTH (m00 = control) and mean/<cell5m>.WTH
(seasonal tier = mean of the 51 members; precipitation means smear rain over many light days,
so use the members for yield ranges). Tiers 1-3 are identical in every member. _source.json
records the seam dates, models and Open-Meteo cost; seams.csv gives, per cell, the mean
difference WN3 - POWER on the days both cover (archived WN3 forecasts vs POWER), as a check on
level jumps at the seam (no bias correction is applied).

Raw API responses are cached per --as-of in DATA/<iso3>/cache/forecast/<as-of>/ (forecasts change
every run, so a set is only reproducible from its cache). Needs OM_API_KEY in REPO/.env (never
printed). Open-Meteo daily values are aggregated over local days (timezone=auto); daily
precipitation_sum is used as served (it can differ from summed hourly values).
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from tokki import paths
from tokki.weather import nasapower
from tokki.weather.cells import read_cells
from tokki.weather.openmeteo import api_key
from tokki.weather.power import fill_short_gaps
from tokki.weather.wth import MISSING, read_header_meta, read_wth_data, render_cell_wth

ENSEMBLE_URL = "https://customer-ensemble-api.open-meteo.com/v1/ensemble"
SEASONAL_URL = "https://customer-seasonal-api.open-meteo.com/v1/seasonal"
WN3_MODEL = "google_weathernext3_ensemble_mean"
SEASONAL_MODEL = "ecmwf_seasonal_seamless"
DAILY = {"SRAD": "shortwave_radiation_sum", "TMAX": "temperature_2m_max",
         "TMIN": "temperature_2m_min", "RAIN": "precipitation_sum"}
COLS = list(DAILY)
WN3_PAST_DAYS = 40
POWER_MAX_GAP = 3   # days; interior POWER gaps up to this length are interpolated


def _log(msg):
    print(msg, flush=True)


class OpenMeteo:
    """Minimal Open-Meteo client: caches raw JSON, never echoes the key or URL."""

    def __init__(self, key, cache: Path, retries=5):
        if not key:
            raise SystemExit("no OM_API_KEY in REPO/.env: the customer endpoints need it")
        self.key, self.cache, self.retries, self.cost = key, cache, retries, 0.0
        cache.mkdir(parents=True, exist_ok=True)

    def get(self, url, name, params):
        f = self.cache / f"{name}.json"
        if f.exists():
            return json.loads(f.read_text())
        q = {**params, "apikey": self.key}
        wait, err = 5.0, ""
        for attempt in range(self.retries):
            try:
                r = requests.get(url, params=q, timeout=120)
            except requests.RequestException as e:
                err = type(e).__name__
            else:
                if r.ok:
                    self.cost += float(r.headers.get("X-RateLimit-Cost", 0) or 0)
                    f.write_text(r.text)
                    return r.json()
                try:
                    err = f"HTTP {r.status_code} {r.json().get('reason', '')}"
                except ValueError:
                    err = f"HTTP {r.status_code}"
                if r.status_code == 400:
                    raise RuntimeError(f"Open-Meteo rejected {name}: {err}")
            time.sleep(wait)
            wait = min(wait * 2, 120)
        raise RuntimeError(f"Open-Meteo {name} failed after {self.retries} tries ({err})")


def daily_frame(payload, suffix=""):
    d = payload["daily"]
    df = pd.DataFrame({c: pd.to_numeric(pd.Series(d[v + suffix]), errors="coerce") for c, v in DAILY.items()})
    df.insert(0, "date", pd.to_datetime(d["time"]))
    return df


def members(payload):
    """Seasonal payload -> {member index: frame}; 0 = control (unsuffixed keys)."""
    keys = payload["daily"].keys()
    ids = sorted({int(k.rsplit("_member", 1)[1]) for k in keys if "_member" in k})
    return {0: daily_frame(payload), **{i: daily_frame(payload, f"_member{i:02d}") for i in ids}}


def clean(df):
    """Physical checks: TMIN <= TMAX (swap), RAIN >= 0, SRAD > 0."""
    df = df.copy()
    sw = df.TMIN > df.TMAX
    df.loc[sw, ["TMAX", "TMIN"]] = df.loc[sw, ["TMIN", "TMAX"]].values
    df["RAIN"] = df.RAIN.clip(lower=0)
    df["SRAD"] = df.SRAD.clip(lower=0.1)
    return df


def last_complete(df):
    """Last date of the leading run of complete, consecutive days."""
    ok = df.dropna(subset=COLS).sort_values("date")
    if ok.empty:
        return None
    gaps = ok.date.diff().dt.days.fillna(1).values
    stop = np.argmax(gaps > 1) if (gaps > 1).any() else len(ok)
    return ok.date.iloc[stop - 1]


def power_daily(lat, lon, start, end, max_gap=POWER_MAX_GAP):
    """NASA POWER daily SRAD/TMAX/TMIN/RAIN at a point, interior gaps <= max_gap days filled
    linearly (as tokki.weather.power does for the gridded files); trailing gaps stay NaN."""
    payload = nasapower.get_json(nasapower.BASE_POINT, {
        "parameters": ",".join(nasapower.WEATHER_PARAMS.values()), "community": "AG",
        "longitude": lon, "latitude": lat, "start": start.strftime("%Y%m%d"),
        "end": end.strftime("%Y%m%d"), "format": "JSON"})
    df = pd.DataFrame({c: nasapower.parse(payload, p) for c, p in nasapower.WEATHER_PARAMS.items()})
    df = df.reindex(pd.date_range(start, end).date)
    a = df[COLS].to_numpy(dtype=float).T.copy()
    fill_short_gaps(a, max_gap)
    out = pd.DataFrame(a.T, columns=COLS)
    out.insert(0, "date", pd.to_datetime(df.index))
    return out


def anomaly_correct(mem, hist, anom):
    """Re-level the seasonal tier: per calendar month, shift (TMAX, TMIN, SRAD) or scale (RAIN) every
    member by the same amount so that the ensemble mean equals the cell's POWER climatology
    (history years) plus the SEAS5 monthly anomaly. Spread and daily sequences are kept."""
    h = hist.assign(y=hist.date.dt.year, m=hist.date.dt.month)
    clim = h.groupby("m")[["TMAX", "TMIN", "SRAD", "RAIN"]].mean()       # per-day means
    a = anom.set_index(anom.time.dt.month)
    allm = pd.concat(mem.values())
    raw = allm.groupby(allm.date.dt.month)[COLS].mean()
    out, info = {}, []
    for k, v in mem.items():
        v = v.copy()
        for mo, idx in v.groupby(v.date.dt.month).groups.items():
            ndays = pd.Period(f"2001-{mo:02d}").days_in_month
            dt_ = float(a.at[mo, "temperature_2m_anomaly"]) if mo in a.index else 0.0
            ds = float(a.at[mo, "shortwave_radiation_anomaly"]) / ndays if mo in a.index else 0.0
            dr = float(a.at[mo, "precipitation_anomaly"]) / ndays if mo in a.index else 0.0
            tgt = {"TMAX": clim.at[mo, "TMAX"] + dt_, "TMIN": clim.at[mo, "TMIN"] + dt_,
                   "SRAD": clim.at[mo, "SRAD"] + ds,
                   "RAIN": max(clim.at[mo, "RAIN"] + dr, 0.1 * clim.at[mo, "RAIN"])}
            for c in ("TMAX", "TMIN", "SRAD"):
                v.loc[idx, c] += tgt[c] - raw.at[mo, c]
            f = tgt["RAIN"] / raw.at[mo, "RAIN"] if raw.at[mo, "RAIN"] > 0 else 1.0
            v.loc[idx, "RAIN"] *= f
            if k == 0:
                info.append({"month": int(mo), "dTMAX": round(tgt["TMAX"] - raw.at[mo, "TMAX"], 2),
                             "dTMIN": round(tgt["TMIN"] - raw.at[mo, "TMIN"], 2),
                             "dSRAD": round(tgt["SRAD"] - raw.at[mo, "SRAD"], 2), "fRAIN": round(f, 3)})
        out[k] = v
    return out, info


def splice_cell(c, hist_dir: Path, om: OpenMeteo, as_of: date, end: date, correct: str = "anomaly"):
    c5, x, y = int(c.cell5m), float(c.x), float(c.y)
    hf = hist_dir / f"{c5}.WTH"
    hist = read_wth_data(hf)
    hist["date"] = pd.to_datetime(hist.DATE.astype(str), format="%Y%j")
    hist = hist[["date"] + COLS]
    insi, elev = read_header_meta(hf) or ("WSTA", MISSING)
    h_end = hist.date.max()

    p = power_daily(y, x, (h_end + timedelta(1)).date(), as_of - timedelta(1))
    p_end = last_complete(p) or h_end
    p = p[p.date <= p_end]

    loc = {"latitude": f"{y:.4f}", "longitude": f"{x:.4f}", "timezone": "auto"}
    w = daily_frame(om.get(ENSEMBLE_URL, f"wn3_{c5}", {**loc, "models": WN3_MODEL, "daily": ",".join(DAILY.values()),
                                                     "past_days": WN3_PAST_DAYS, "forecast_days": 15}))
    w_ok = w.dropna(subset=COLS)
    if w_ok.empty or w_ok.date.min() > p_end + timedelta(1):
        raise RuntimeError(f"{c5}: WN3 archive starts {w_ok.date.min() if len(w_ok) else 'never'}, "
                           f"after the POWER end {p_end.date()}")
    over = p.merge(w_ok, on="date", suffixes=("_p", "_w"))
    seam = {"cell5m": c5, "overlap_days": len(over),
            **{f"d{v}": round(float((over[f'{v}_w'] - over[f'{v}_p']).mean()), 2) if len(over) else np.nan
               for v in COLS}}
    w = w_ok[(w_ok.date > p_end)]
    w_end = last_complete(w)
    w = w[w.date <= w_end]

    days = (end - as_of).days + 1
    s = om.get(SEASONAL_URL, f"seasonal_{c5}", {**loc, "models": SEASONAL_MODEL,
                                                 "daily": ",".join(DAILY.values()), "forecast_days": min(days, 215)})
    mem = {k: v[(v.date > w_end) & (v.date <= pd.Timestamp(end))] for k, v in members(s).items()}
    corr = []
    if correct == "anomaly":
        an = om.get(SEASONAL_URL, f"anomaly_{c5}", {**loc, "models": "ecmwf_seas5", "monthly":
                    "temperature_2m_anomaly,precipitation_anomaly,shortwave_radiation_anomaly"})["monthly"]
        an = pd.DataFrame(an).assign(time=lambda d: pd.to_datetime(d.time))
        mem, corr = anomaly_correct(mem, hist[hist.date.dt.year >= 1995], an)
        seam.update({f"corr_m{r['month']:02d}": r for r in corr[:1]})
    mean = pd.concat(mem.values()).groupby("date", as_index=False)[COLS].mean()

    base = pd.concat([hist, p, w], ignore_index=True)
    out = {}
    for name, tail in [("mean", mean)] + [(f"m{k:02d}", v) for k, v in sorted(mem.items())]:
        df = clean(pd.concat([base, tail], ignore_index=True))
        dd = df.date.diff().dt.days.iloc[1:]
        if (dd != 1).any() or df[COLS].isna().any().any():
            raise RuntimeError(f"{c5} {name}: gap or missing value after splicing")
        if df.date.max() < pd.Timestamp(end):
            raise RuntimeError(f"{c5} {name}: ends {df.date.max().date()}, before --end {end}")
        out[name] = render_cell_wth(c5, x, y, pd.DatetimeIndex(df.date), df.SRAD.values, df.TMAX.values,
                                    df.TMIN.values, df.RAIN.values, insi=insi, elev=elev)
    seams = {"history_end": h_end.date().isoformat(), "power_end": p_end.date().isoformat(),
             "wn3_end": w_end.date().isoformat(), "end": end.isoformat()}
    return out, seam, seams, corr


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso3", required=True)
    ap.add_argument("--cells", required=True, help="unit-information .jsonl, cell list, or WTH dir")
    ap.add_argument("--history", required=True, help="existing weather set (under the data root)")
    ap.add_argument("--end", required=True, help="last day to write (YYYY-MM-DD)")
    ap.add_argument("--as-of", default=date.today().isoformat())
    ap.add_argument("--set", required=True, help="output set name under DATA/<iso3>/weather/")
    ap.add_argument("--correct", choices=["anomaly", "none"], default="anomaly",
                    help="seasonal tier: re-level to POWER climatology + SEAS5 monthly anomaly (default), or raw")
    a = ap.parse_args(argv)
    as_of, end = date.fromisoformat(a.as_of), date.fromisoformat(a.end)
    if as_of != date.today():
        _log(f"note: --as-of {as_of} is not today; only cached responses for that date reproduce it")
    iso = a.iso3.lower()
    cells = read_cells(a.cells)
    hist_dir = paths.DATA / a.history
    out_dir = paths.DATA / iso / "weather" / a.set
    om = OpenMeteo(api_key(), paths.DATA / iso / "cache" / "forecast" / as_of.isoformat())
    _log(f"{len(cells)} cells, as of {as_of}, through {end} -> {out_dir}")
    seam_rows, spans, corr_rows = [], {}, []
    for i, c in enumerate(cells.itertuples(), 1):
        files, seam, sp, corr = splice_cell(c, hist_dir, om, as_of, end, a.correct)
        corr_rows += [{"cell5m": int(c.cell5m), **r} for r in corr]
        for name, text in files.items():
            d = out_dir / name
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{int(c.cell5m)}.WTH").write_text(text)
        seam_rows.append(seam)
        spans.setdefault(json.dumps(sp, sort_keys=True), []).append(int(c.cell5m))
        if i % 10 == 0 or i == len(cells):
            _log(f"  {i}/{len(cells)} cells (Open-Meteo cost so far {om.cost:.1f})")
    seams = pd.DataFrame(seam_rows)
    seams.drop(columns=[c for c in seams if c.startswith("corr_")]).to_csv(out_dir / "seams.csv", index=False)
    if corr_rows:
        cr = pd.DataFrame(corr_rows)
        cr.to_csv(out_dir / "seasonal_correction.csv", index=False)
        _log("seasonal correction (mean over cells; target - raw ensemble mean):\n"
             + cr.groupby("month")[["dTMAX", "dTMIN", "dSRAD", "fRAIN"]].mean().round(2).to_string())
    meta = {"as_of": as_of.isoformat(), "end": end.isoformat(), "history": a.history,
            "tiers": ["history (existing .WTH)", "NASA POWER point", f"Open-Meteo {WN3_MODEL}",
                      f"Open-Meteo {SEASONAL_MODEL} (m00 control + members; mean = member mean)"],
            "seams": [{**json.loads(k), "cells": len(v)} for k, v in spans.items()],
            "members": sorted(p.name for p in out_dir.iterdir() if p.is_dir()),
            "seasonal_correction": a.correct, "open_meteo_cost": round(om.cost, 2), "cells": int(len(cells))}
    (out_dir / "_source.json").write_text(json.dumps(meta, indent=1))
    _log(json.dumps(meta["seams"], indent=1))
    _log("WN3 - POWER on overlapping days (mean over cells): "
         + ", ".join(f"{v} {seams[f'd{v}'].mean():+.2f}" for v in COLS)
         + f" (median {seams.overlap_days.median():.0f} days)")
    _log(f"Open-Meteo cost {om.cost:.1f} calls")


if __name__ == "__main__":
    main()
