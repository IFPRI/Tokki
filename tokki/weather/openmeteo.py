"""Open-Meteo historical weather -> DSSAT .WTH for any list of 5-arcmin cells.

    python -m tokki.weather.openmeteo --iso3 bol \\
        --cells data/bol/inputs/unit-information-smoke.jsonl \\
        --start 2015-01-01 --end 2017-12-31 --set smoke_om

Source: the Open-Meteo Historical Weather API (reanalysis), daily
temperature_2m_max/min (degC), precipitation_sum (mm) and shortwave_radiation_sum
(MJ/m2/day). Days are aggregated in each cell's local time zone (timezone=auto).

Models (`--model`, recorded in the cache path and in _source.json):
  era5_seamless (default)  ERA5-Land 0.1 deg where it has the variable, ERA5 0.25 deg
                           otherwise. In practice: temperature from ERA5-Land, rain and
                           radiation from ERA5.
  era5                     ERA5 0.25 deg for every variable.
  era5_land                ERA5-Land only. Open-Meteo serves NO rain or radiation for it,
                           so it cannot make a complete .WTH on its own.
Open-Meteo corrects temperature to the elevation of the requested point (its 90 m
DEM), and returns that elevation, which goes into the .WTH header (ELEV).

API key: OM_API_KEY in the repo .env (gitignored) selects the customer endpoint;
without it the free endpoint is used (non-commercial, low daily limit). The key is
never printed or written anywhere.

Cost: Open-Meteo counts one call per location per 14 days per 10 variables
(X-RateLimit-Cost header; minimum 1 per location). 4 variables x 31 years is about
323 calls per location, so the run prints an estimate first and refuses to start
above --budget (default 200,000) unless you raise it. `--snap 0.25` (with
--model era5) requests each 0.25-deg grid node once instead of every cell: about 9x
fewer calls, at the price of losing the per-cell elevation correction.

Cache: DATA/<iso3>/cache/openmeteo/<model>/<lat>_<lon>.npz, one file per requested
location holding every completed past year fetched so far. A re-run fetches only
the years a location is missing. If data are still missing the run writes nothing
and exits 2 (re-run to resume), unless --allow-missing (same contract as power.py).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import requests

from .. import paths
from .cells import read_cells
from .power import default_insi, fill_short_gaps
from .wth import MISSING, date_column, render_cell_wth

FREE_URL = "https://archive-api.open-meteo.com/v1/archive"
CUSTOMER_URL = "https://customer-archive-api.open-meteo.com/v1/archive"
DAILY = {  # Tokki variable -> Open-Meteo daily variable
    "SRAD": "shortwave_radiation_sum",
    "TMAX": "temperature_2m_max",
    "TMIN": "temperature_2m_min",
    "RAIN": "precipitation_sum",
}
PARAMS = tuple(DAILY)
MODELS = ("era5_seamless", "era5", "era5_land")
DEFAULT_BUDGET = 200_000


def _log(msg: str) -> None:
    print(msg, flush=True)


def api_key() -> str | None:
    try:
        from dotenv import load_dotenv
        load_dotenv(paths.REPO / ".env")
    except ImportError:
        pass
    return os.environ.get("OM_API_KEY") or None


def call_cost(n_days: int, n_vars: int = len(DAILY)) -> float:
    """Open-Meteo's charge for one location (matches the X-RateLimit-Cost header)."""
    return max(1.0, n_days / 14 * n_vars / 10)


def loc_key(lat: float, lon: float) -> tuple[float, float]:
    return (round(float(lat), 4), round(float(lon), 4))


def snap(v: float, step: float) -> float:
    return round(round(v / step) * step, 4)


def cell_locations(cells: pd.DataFrame, snap_deg: float | None) -> list[tuple[float, float]]:
    """Requested (lat, lon) per cell: the cell centre, or the nearest snap_deg node."""
    if snap_deg:
        return [loc_key(snap(y, snap_deg), snap(x, snap_deg)) for x, y in zip(cells.x, cells.y)]
    return [loc_key(y, x) for x, y in zip(cells.x, cells.y)]


# ---- cache -----------------------------------------------------------------------

def cache_file(cache_dir: Path, loc: tuple[float, float]) -> Path:
    return cache_dir / f"{loc[0]:.4f}_{loc[1]:.4f}.npz"


def load_loc(cache_dir: Path, loc) -> dict | None:
    f = cache_file(cache_dir, loc)
    if not f.is_file():
        return None
    z = np.load(f)
    return {"dates": z["dates"], **{p: z[p] for p in PARAMS},
            "elevation": float(z["elevation"]), "grid": tuple(z["grid"])}


def save_loc(cache_dir: Path, loc, rec: dict) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    f = cache_file(cache_dir, loc)
    tmp = f.with_name(f.name + ".tmp.npz")
    np.savez_compressed(tmp, dates=rec["dates"], elevation=rec["elevation"],
                        grid=np.array(rec["grid"]), **{p: rec[p] for p in PARAMS})
    os.replace(tmp, f)


def merge(old: dict | None, new: dict) -> dict:
    """Union of two location records by date (new wins on overlap)."""
    if old is None:
        return new
    keep = ~np.isin(old["dates"], new["dates"])
    dates = np.concatenate([old["dates"][keep], new["dates"]])
    order = np.argsort(dates)
    out = {"dates": dates[order], "elevation": new["elevation"], "grid": new["grid"]}
    for p in PARAMS:
        out[p] = np.concatenate([old[p][keep], new[p]])[order]
    return out


def cached_years(rec: dict | None) -> set[int]:
    if rec is None:
        return set()
    return {int(d) // 1000 for d in rec["dates"]}


def yyyyddd(d: date) -> int:
    return d.year * 1000 + d.timetuple().tm_yday


# ---- fetch -----------------------------------------------------------------------

def parse_response(payload, locs) -> dict:
    """Open-Meteo JSON (one object or a list, in request order) -> {loc: record}."""
    items = payload if isinstance(payload, list) else [payload]
    if len(items) != len(locs):
        raise ValueError(f"asked for {len(locs)} locations, got {len(items)}")
    out = {}
    for loc, it in zip(locs, items):
        d = it["daily"]
        dates = np.array([yyyyddd(date.fromisoformat(t)) for t in d["time"]], dtype=np.int32)
        rec = {"dates": dates, "elevation": float(it.get("elevation", MISSING)),
               "grid": (float(it["latitude"]), float(it["longitude"]))}
        for p, var in DAILY.items():
            rec[p] = np.array([np.nan if v is None else v for v in d[var]], dtype=np.float32)
        out[loc] = rec
    return out


class Client:
    def __init__(self, model: str, key: str | None, *, cell_selection: str = "land",
                 timeout: int = 180, retries: int = 5):
        self.model, self.key = model, key
        self.url = CUSTOMER_URL if key else FREE_URL
        self.cell_selection, self.timeout, self.retries = cell_selection, timeout, retries
        self.spent = 0.0
        self.remaining = None
        self._lock = threading.Lock()

    def fetch(self, locs, start: date, end: date) -> dict:
        q = {"latitude": ",".join(f"{a:.4f}" for a, _ in locs),
             "longitude": ",".join(f"{b:.4f}" for _, b in locs),
             "start_date": start.isoformat(), "end_date": end.isoformat(),
             "daily": ",".join(DAILY.values()), "timezone": "auto",
             "models": self.model, "cell_selection": self.cell_selection}
        if self.key:
            q["apikey"] = self.key
        wait = 5.0
        for attempt in range(self.retries):
            try:
                r = requests.get(self.url, params=q, timeout=self.timeout)
            except requests.RequestException as e:
                err = type(e).__name__          # never echo the URL: it holds the key
            else:
                if r.status_code == 200:
                    with self._lock:
                        self.spent += float(r.headers.get("X-RateLimit-Cost", 0) or 0)
                        rem = r.headers.get("X-RateLimit-Remaining")
                        if rem is not None:
                            self.remaining = float(rem)
                    return parse_response(r.json(), locs)
                try:
                    reason = r.json().get("reason", "")
                except ValueError:
                    reason = r.text[:200]
                if r.status_code == 400:
                    raise RuntimeError(f"Open-Meteo rejected the request: {reason}")
                err = f"HTTP {r.status_code} {reason}"
                ra = r.headers.get("Retry-After")
                if ra and ra.isdigit():
                    wait = max(wait, float(ra))
            if attempt < self.retries - 1:
                _log(f"  retry {attempt + 1}/{self.retries - 1} in {wait:.0f}s ({err})")
                time.sleep(wait)
                wait = min(wait * 2, 300)
        raise RuntimeError(f"Open-Meteo request failed after {self.retries} tries ({err})")


def cacheable_years(rec: dict, years, today: date) -> list[int]:
    """Past years whose 31 December arrived complete (archive lags a few days)."""
    out = []
    for y in years:
        if y >= today.year:
            continue
        i = np.where(rec["dates"] == y * 1000 + (366 if pd.Timestamp(y, 12, 31).is_leap_year else 365))[0]
        if len(i) and all(not np.isnan(rec[p][i[0]]) for p in PARAMS):
            out.append(y)
    return out


def fetch_missing(client: Client, todo: dict, start: date, end: date, cache_dir: Path,
                  mem: dict, *, batch: int = 20, workers: int = 3, today: date | None = None):
    """Fetch the missing years for every location in todo {loc: sorted missing years}.

    Locations with the same missing-year span go in one request (up to `batch`).
    Completed past years go to the cache; everything fetched also lands in `mem`.
    """
    today = today or date.today()
    groups: dict[tuple[int, int], list] = {}
    for loc, yrs in todo.items():
        groups.setdefault((min(yrs), max(yrs)), []).append(loc)
    jobs = []
    for (y0, y1), locs in groups.items():
        s = max(start, date(y0, 1, 1))
        e = min(end, date(y1, 12, 31))
        for i in range(0, len(locs), batch):
            jobs.append((locs[i:i + batch], s, e))
    _log(f"  {len(jobs)} request(s) of up to {batch} locations, {workers} worker(s)")
    failed = []
    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(client.fetch, locs, s, e): (locs, s, e) for locs, s, e in jobs}
        for f in as_completed(futs):
            locs, s, e = futs[f]
            try:
                got = f.result()
            except Exception as err:            # noqa: BLE001 - report and continue
                _log(f"  ** failed: {len(locs)} location(s) {s}..{e}: {err}")
                failed.append(futs[f])
                continue
            for loc, rec in got.items():
                yrs = cacheable_years(rec, range(s.year, e.year + 1), today)
                if yrs:
                    sel = np.isin(rec["dates"] // 1000, yrs)
                    part = {"dates": rec["dates"][sel], "elevation": rec["elevation"],
                            "grid": rec["grid"], **{p: rec[p][sel] for p in PARAMS}}
                    save_loc(cache_dir, loc, merge(load_loc(cache_dir, loc), part))
                mem[loc] = merge(mem.get(loc), rec)
            done += 1
            if done % 25 == 0 or done == len(jobs):
                _log(f"  {done}/{len(jobs)} requests ({time.time() - t0:.0f}s, "
                     f"{client.spent:,.0f} calls spent)")
    return failed


# ---- generate --------------------------------------------------------------------

def generate(cells: pd.DataFrame, start: date, end: date, out_dir: Path, cache_dir: Path, *,
             model: str = "era5_seamless", insi: str = "WSTA", snap_deg: float | None = None,
             budget: float = DEFAULT_BUDGET, offline: bool = False, dry_run: bool = False,
             allow_missing: bool = False, fill_gaps: int = 0, batch: int = 20,
             workers: int = 3, client: Client | None = None, today: date | None = None) -> int:
    """Library entry point. 0 = written, 2 = data missing (nothing written), 3 = over budget."""
    today = today or date.today()
    last_avail = today - timedelta(days=6)
    if end > last_avail:
        _log(f"note: Open-Meteo's archive lags ~5 days; days after {last_avail} may be missing")
    years = list(range(start.year, end.year + 1))
    locs = cell_locations(cells, snap_deg)
    uniq = list(dict.fromkeys(locs))
    _log(f"{len(cells)} cells -> {len(uniq)} location(s) (model {model}"
         + (f", snapped to {snap_deg} deg" if snap_deg else ", cell centres") + f"), {start}..{end}")

    mem: dict = {}
    todo: dict = {}
    for loc in uniq:
        rec = load_loc(cache_dir, loc)
        if rec is not None:
            mem[loc] = rec
        miss = sorted(set(years) - cached_years(rec))
        if miss:
            todo[loc] = miss
    est = sum(call_cost((min(end, date(max(y), 12, 31)) - max(start, date(min(y), 1, 1))).days + 1)
              for y in todo.values())
    _log(f"cache {cache_dir}: {len(uniq) - len(todo)} complete, {len(todo)} to fetch "
         f"-> about {est:,.0f} API call(s)")
    if todo and not offline:
        if dry_run:
            _log("dry run: nothing fetched or written")
            return 0
        if est > budget:
            _log(f"** estimate {est:,.0f} exceeds --budget {budget:,.0f}. Nothing fetched. "
                 "Raise --budget, use fewer cells/years, or --model era5 --snap 0.25. **")
            return 3
        client = client or Client(model, api_key())
        if client.key is None:
            _log("warning: no OM_API_KEY in .env; using the free endpoint (low daily limit)")
        failed = fetch_missing(client, todo, start, end, cache_dir, mem,
                               batch=batch, workers=workers, today=today)
        _log(f"spent {client.spent:,.1f} call(s)"
             + (f"; {client.remaining:,.0f} left this month" if client.remaining is not None else ""))
        if failed:
            _log(f"** {len(failed)} request(s) failed. Re-run to resume (cache is kept). **")
            if not allow_missing:
                return 2

    dates = pd.date_range(start, end, freq="D")
    want = np.array([yyyyddd(d) for d in dates.date], dtype=np.int32)
    series = {}
    n_missing = 0
    for loc in uniq:
        rec = mem.get(loc)
        vals = {p: np.full(len(want), np.nan, dtype=np.float32) for p in PARAMS}
        elev = MISSING
        if rec is not None:
            pos = {int(d): i for i, d in enumerate(rec["dates"])}
            idx = np.array([pos.get(int(d), -1) for d in want])
            ok = idx >= 0
            for p in PARAMS:
                vals[p][ok] = rec[p][idx[ok]]
            elev = rec["elevation"]
        if fill_gaps:
            for p in PARAMS:
                fill_short_gaps(vals[p][None, :], fill_gaps)
        n_missing += sum(int(np.isnan(vals[p]).sum()) for p in PARAMS)
        series[loc] = (vals, elev)
    if n_missing:
        _log(f"** {n_missing} missing location-day value(s). **")
        if not allow_missing:
            _log("Nothing written. Re-run to resume, or --allow-missing to write -99.0.")
            return 2

    out_dir.mkdir(parents=True, exist_ok=True)
    dc = date_column(dates)
    for row, loc in zip(cells.itertuples(index=False), locs):
        vals, elev = series[loc]
        txt = render_cell_wth(int(row.cell5m), float(row.x), float(row.y), dates,
                              vals["SRAD"], vals["TMAX"], vals["TMIN"], vals["RAIN"],
                              insi=insi, elev=elev, datecol=dc)
        tmp = out_dir / f"{int(row.cell5m)}.WTH.tmp"
        tmp.write_text(txt)
        os.replace(tmp, out_dir / f"{int(row.cell5m)}.WTH")
    (out_dir / "_source.json").write_text(json.dumps({
        "source": "Open-Meteo Historical Weather API (https://open-meteo.com), CC BY 4.0; "
                  "underlying ERA5/ERA5-Land: Copernicus Climate Change Service",
        "model": model, "daily": DAILY, "timezone": "auto", "snap_deg": snap_deg,
        "start": start.isoformat(), "end": end.isoformat(),
        "files": len(list(out_dir.glob("*.WTH"))),
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }, indent=2) + "\n")
    _log(f"DONE: {len(cells)} .WTH written -> {out_dir}")
    return 0


def _parse_date(s: str, end: bool) -> date:
    if len(s) == 4 and s.isdigit():
        return date(int(s), 12, 31) if end else date(int(s), 1, 1)
    return date.fromisoformat(s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tokki.weather.openmeteo",
                                 description="Open-Meteo historical daily -> DSSAT .WTH per 5-arcmin cell.")
    ap.add_argument("--iso3", required=True, help="country code; picks default folders")
    ap.add_argument("--cells", help="csv/jsonl with cell5m,x,y "
                    "(default DATA/<iso3>/inputs/spam-cells-<iso3>.csv)")
    ap.add_argument("--only", help="comma-separated cell5m ids to restrict the cell list")
    ap.add_argument("--start", required=True, help="first year (YYYY) or date (YYYY-MM-DD)")
    ap.add_argument("--end", required=True, help="last year (YYYY) or date (YYYY-MM-DD)")
    ap.add_argument("--model", default="era5_seamless", choices=MODELS)
    ap.add_argument("--snap", type=float, metavar="DEG",
                    help="request the nearest DEG-degree node instead of each cell centre")
    ap.add_argument("--set", dest="wset", help="weather set name (default <start>-<end>_<iso3>-om)")
    ap.add_argument("--out", help="output folder (default DATA/<iso3>/weather/<set>)")
    ap.add_argument("--cache", help="cache folder (default DATA/<iso3>/cache/openmeteo/<model>)")
    ap.add_argument("--insi", help="4-char station code for the header (default per country)")
    ap.add_argument("--budget", type=float, default=DEFAULT_BUDGET,
                    help=f"refuse to start if the estimate exceeds this many calls (default {DEFAULT_BUDGET:,})")
    ap.add_argument("--dry-run", action="store_true", help="print the call estimate and stop")
    ap.add_argument("--offline", action="store_true", help="use the cache only")
    ap.add_argument("--allow-missing", action="store_true", help="write missing data as -99.0")
    ap.add_argument("--fill-gaps", type=int, default=0, metavar="DAYS",
                    help="interpolate interior gaps up to DAYS long (default off)")
    ap.add_argument("--batch", type=int, default=20, help="locations per request (default 20)")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args(argv)

    iso3 = a.iso3.lower()
    start, end = _parse_date(a.start, False), _parse_date(a.end, True)
    cells_path = Path(a.cells) if a.cells else paths.inputs(iso3) / f"spam-cells-{iso3}.csv"
    only = [int(c) for c in a.only.split(",")] if a.only else None
    cells = read_cells(cells_path, only=only)
    if cells.empty:
        _log(f"no cells selected from {cells_path}")
        return 1
    wset = a.wset or f"{a.start[:4]}-{a.end[:4]}_{iso3}-om"
    out = Path(a.out) if a.out else paths.weather(iso3, wset)
    cache = Path(a.cache) if a.cache else paths.cache(iso3) / "openmeteo" / a.model
    return generate(cells, start, end, out, cache, model=a.model,
                    insi=a.insi or default_insi(iso3), snap_deg=a.snap, budget=a.budget,
                    offline=a.offline, dry_run=a.dry_run, allow_missing=a.allow_missing,
                    fill_gaps=a.fill_gaps, batch=a.batch, workers=a.workers)


if __name__ == "__main__":
    sys.exit(main())
