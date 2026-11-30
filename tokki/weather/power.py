"""NASA POWER daily -> DSSAT .WTH for any list of 5-arcmin cells (any country).

    python -m tokki.weather.power --iso3 bra --cells data/bra/inputs/cells.csv \\
        --start 1995 --end 2025 --set 1995-2025_bra-mzsb

How it works
  1. Each cell snaps to the POWER grid point serving each variable: MERRA-2
     (0.5 x 0.625 deg) for TMAX/TMIN/RAIN, the 1-deg grid for SRAD. The two grids
     are kept apart throughout (see tokki.weather.nasapower for why).
  2. Every cached tile file in the cache folder is read and indexed by grid
     COORDINATE, so a cache built for one cell set serves any other cell set.
  3. Only (tile, year, variable) requests whose points are still missing are sent
     to the POWER REGIONAL endpoint: 10 x 10 deg tiles, one variable-year each,
     rate-limited, Retry-After aware, with a circuit breaker on sustained 429s and
     several passes. Completed past years are cached as
     {lat0}_{lon0}_{year}_{VAR}.npz (vals, lat, lon) with every returned point.
  4. If anything is still missing the run stops with exit code 2 before writing
     (re-run the same command to resume), unless --allow-missing.
  5. One {cell5m}.WTH per cell, written atomically.

Replaces hindcast/gen_weather*.py, fill_missing.py, srad_fix.py, run_regional.sh,
finish_weather.sh, us-weather/gen_weather_us_new.py and brazil-weather/gen_weather_bra.py.
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from .. import paths
from . import nasapower as npw
from .cells import read_cells
from .wth import MISSING, date_column, read_header_meta, render_cell_wth

PARAMS = tuple(npw.WEATHER_PARAMS)  # SRAD, TMAX, TMIN, RAIN
TILE = 10                           # degrees per regional request side
DEFAULT_INSI = {"usa": "USAW", "bra": "BRAZ", "bol": "BOLI"}


def default_insi(iso3: str) -> str:
    return DEFAULT_INSI.get(iso3.lower(), (iso3.upper() + "W")[:4])


def _log(msg: str) -> None:
    print(msg, flush=True)


class RateLimiter:
    """Space request starts globally to at most `rate` per second."""

    def __init__(self, rate: float):
        self.min_int = 1.0 / rate if rate > 0 else 0.0
        self._lock = threading.Lock()
        self._next = 0.0

    def __call__(self) -> None:
        with self._lock:
            now = time.time()
            t = max(now, self._next)
            self._next = t + self.min_int
        if t > now:
            time.sleep(t - now)


class PowerGrid:
    """Daily POWER values for every grid point a cell set needs, per variable."""

    def __init__(self, cells: pd.DataFrame, start: date, end: date):
        if end < start:
            raise ValueError("end before start")
        self.cells = cells
        self.start, self.end = start, end
        self.dates = pd.date_range(start, end, freq="D")
        self.years = list(range(start.year, end.year + 1))
        xs, ys = cells["x"].to_numpy(), cells["y"].to_numpy()
        # Per-cell grid point for each variable, and the sorted unique point list.
        self.cell_point = {p: [npw.grid_point(p, x, y) for x, y in zip(xs, ys)] for p in PARAMS}
        self.points = {p: sorted(set(self.cell_point[p])) for p in PARAMS}
        self.index = {p: {pt: i for i, pt in enumerate(self.points[p])} for p in PARAMS}
        n = len(self.dates)
        self.values = {p: np.full((len(self.points[p]), n), np.nan, dtype=np.float32) for p in PARAMS}
        self.have = {p: np.zeros((len(self.points[p]), len(self.years)), dtype=bool) for p in PARAMS}
        # Tile origins are anchored on each grid's own points (SRAD tiles may differ
        # from MERRA-2 tiles; anchoring SRAD on MERRA-2 points can leave SRAD points
        # outside every tile).
        self.origin = {}
        for p in PARAMS:
            lats = [a for a, _ in self.points[p]]
            lons = [b for _, b in self.points[p]]
            self.origin[p] = (int(np.floor(min(lats))), int(np.floor(min(lons))))
        self._lock = threading.Lock()

    # -- bookkeeping
    def _year_span(self, yr: int) -> tuple[int, int, int]:
        """(first day index in self.dates, first day-of-year offset, n days) for yr."""
        a = max(self.start, date(yr, 1, 1))
        b = min(self.end, date(yr, 12, 31))
        return (a - self.start).days, (a - date(yr, 1, 1)).days, (b - a).days + 1

    def fill(self, param: str, yr: int, lat, lon, vals: np.ndarray) -> int:
        """Copy rows of a (n_points, days_in_year) block into the grid. Returns rows used."""
        idx = self.index[param]
        rows = [(idx[k], r) for r, k in enumerate(map(npw.key, lat, lon)) if k in idx]
        if not rows:
            return 0
        i0, d0, n = self._year_span(yr)
        yi = self.years.index(yr)
        gi = np.array([g for g, _ in rows], dtype=np.int64)
        ri = np.array([r for _, r in rows], dtype=np.int64)
        block = vals[ri, d0:d0 + n]
        with self._lock:
            self.values[param][gi, i0:i0 + block.shape[1]] = block
            self.have[param][gi, yi] = True
        return len(rows)

    def missing(self, param: str, yr: int) -> list[tuple[float, float]]:
        yi = self.years.index(yr)
        return [pt for pt, ok in zip(self.points[param], self.have[param][:, yi]) if not ok]

    def tile_of(self, param: str, pt: tuple[float, float]) -> tuple[int, int]:
        """Origin of the half-open tile [la, la+10) x [lo, lo+10) holding pt."""
        la0, lo0 = self.origin[param]
        return (la0 + TILE * int((pt[0] - la0) // TILE), lo0 + TILE * int((pt[1] - lo0) // TILE))

    def missing_jobs(self) -> list[tuple[tuple[int, int], int, str]]:
        jobs = set()
        for p in PARAMS:
            for yr in self.years:
                for pt in self.missing(p, yr):
                    jobs.add((self.tile_of(p, pt), yr, p))
        return sorted(jobs, key=lambda j: (j[1], j[2], j[0]))

    # -- cache
    def load_cache(self, cache_dir: Path) -> dict:
        stats = {"files": 0, "legacy_skipped": 0}
        for p in PARAMS:
            for yr in self.years:
                if not self.missing(p, yr):
                    continue
                for f in sorted(cache_dir.glob(f"*_{yr}_{p}.npz")):
                    with np.load(f) as z:
                        if "lat" not in z.files:
                            # Pre-2026-09-20 caches stored row indices into one cell
                            # set's point list; they cannot be trusted for another set.
                            # Convert them with tokki.weather.legacy_cache.
                            stats["legacy_skipped"] += 1
                            continue
                        self.fill(p, yr, z["lat"], z["lon"], z["vals"])
                    stats["files"] += 1
                    if not self.missing(p, yr):
                        break
        return stats


def fetch_tile(origin, yr: int, param: str, *, limiter=None, retries: int = 3,
               today: date | None = None):
    """One REGIONAL request -> (lat, lon, vals[n, days_in_year], cacheable)."""
    today = today or date.today()
    la, lo = origin
    y0, y1 = date(yr, 1, 1), date(yr, 12, 31)
    # POWER has no future data and lags real time by days; the current year is
    # requested up to the last finished day and never cached (it would go stale).
    cacheable = y1 < today - timedelta(days=30)
    end = y1 if cacheable else min(y1, today - timedelta(days=1))
    payload = npw.get_json(npw.BASE_REGIONAL,
                           npw.regional_query(param, la, la + TILE, lo, lo + TILE, y0, end),
                           timeout=180, retries=retries, before_request=limiter)
    feats = payload["features"]
    ndays = (y1 - y0).days + 1
    pname = npw.WEATHER_PARAMS[param]
    lat = np.empty(len(feats))
    lon = np.empty(len(feats))
    vals = np.full((len(feats), ndays), np.nan, dtype=np.float32)
    for r, f in enumerate(feats):
        lon[r], lat[r] = f["geometry"]["coordinates"][:2]
        ser = f["properties"]["parameter"][pname]
        for k, v in ser.items():
            d = (date(int(k[:4]), int(k[4:6]), int(k[6:8])) - y0).days
            if v is not None and float(v) != npw.FILL:
                vals[r, d] = v
    if not len(feats):
        raise RuntimeError(f"no features returned for {param} {yr} tile {origin}")
    return lat, lon, vals, cacheable


def save_tile(cache_dir: Path, origin, yr: int, param: str, lat, lon, vals) -> None:
    cp = cache_dir / f"{origin[0]}_{origin[1]}_{yr}_{param}.npz"
    tmp = cp.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, vals=vals.astype(np.float32), lat=np.asarray(lat, dtype=np.float64),
                        lon=np.asarray(lon, dtype=np.float64))
    os.replace(tmp, cp)


def fetch_missing(grid: PowerGrid, cache_dir: Path, *, workers: int = 3, rate: float = 2.0,
                  passes: int = 3, pass_wait: float = 120.0, breaker: int = 40) -> list:
    """Fetch every (tile, year, variable) still missing. Returns jobs left unresolved."""
    limiter = RateLimiter(rate)
    done = set()   # jobs fetched successfully this run; never re-requested
    for pss in range(1, passes + 1):
        jobs = [j for j in grid.missing_jobs() if j not in done]
        if not jobs:
            break
        _log(f"pass {pss}: {len(jobs)} request(s) to POWER")
        prog = {"ok": 0, "fail": 0}
        consec = [0]
        tripped = threading.Event()
        lock = threading.Lock()

        def run(job):
            if tripped.is_set():
                return
            origin, yr, p = job
            try:
                lat, lon, vals, cacheable = fetch_tile(origin, yr, p, limiter=limiter)
            except Exception as e:
                with lock:
                    prog["fail"] += 1
                    consec[0] += 1
                    if consec[0] >= breaker and not tripped.is_set():
                        tripped.set()
                        _log(f"  circuit breaker: {breaker} consecutive failures ({e}); "
                             "ending this pass")
                return
            if cacheable:
                save_tile(cache_dir, origin, yr, p, lat, lon, vals)
            if grid.fill(p, yr, lat, lon, vals) == 0:
                _log(f"  WARNING: {p} {yr} tile {origin}: no returned point is on the "
                     f"{npw.PARAM_GRID[p]} grid - wrong grid for this variable?")
            with lock:
                prog["ok"] += 1
                consec[0] = 0
                done.add(job)

        t0 = time.time()
        with ThreadPoolExecutor(workers) as ex:
            futs = [ex.submit(run, j) for j in jobs]
            for k, _ in enumerate(as_completed(futs), 1):
                if k % 100 == 0:
                    el = time.time() - t0
                    _log(f"  [{k}/{len(jobs)}] ok={prog['ok']} fail={prog['fail']} "
                         f"ETA {(len(jobs) - k) / (k / el) / 60:.0f} min")
        _log(f"  pass {pss}: ok={prog['ok']} fail={prog['fail']} ({time.time() - t0:.0f}s)")
        left = [j for j in grid.missing_jobs() if j not in done]
        if left and pss < passes:
            _log(f"  {len(left)} still missing; waiting {pass_wait:.0f}s before the next pass")
            time.sleep(pass_wait)
    return [j for j in grid.missing_jobs() if j not in done]


def fill_short_gaps(a: np.ndarray, max_gap: int) -> int:
    """Linearly interpolate interior NaN runs of length <= max_gap, in place, per row."""
    if max_gap <= 0:
        return 0
    n = 0
    for row in a:
        nan = np.isnan(row)
        if not nan.any() or nan.all():
            continue
        edges = np.diff(np.concatenate(([0], nan.view(np.int8), [0])))
        for s, e in zip(np.where(edges == 1)[0], np.where(edges == -1)[0]):
            if s == 0 or e == len(row) or e - s > max_gap:
                continue
            row[s:e] = np.interp(np.arange(s, e), [s - 1, e], [row[s - 1], row[e]])
            n += e - s
    return n


def write_cells(grid: PowerGrid, out_dir: Path, *, insi: str, header_from: Path | None = None) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    dc = date_column(grid.dates)
    has_elev = "elev" in grid.cells.columns
    n_hdr = 0
    t0 = time.time()
    for k, row in enumerate(grid.cells.itertuples(index=False)):
        c5, x, y = int(row.cell5m), float(row.x), float(row.y)
        v = {p: grid.values[p][grid.index[p][grid.cell_point[p][k]]] for p in PARAMS}
        cinsi, elev = insi, (float(row.elev) if has_elev and pd.notna(row.elev) else MISSING)
        if header_from is not None:
            meta = read_header_meta(header_from / f"{c5}.WTH")
            if meta:
                cinsi, elev = meta
                n_hdr += 1
        txt = render_cell_wth(c5, x, y, grid.dates, v["SRAD"], v["TMAX"], v["TMIN"], v["RAIN"],
                              insi=cinsi, elev=elev, datecol=dc)
        tmp = out_dir / f"{c5}.WTH.tmp"
        tmp.write_text(txt)
        os.replace(tmp, out_dir / f"{c5}.WTH")
        if (k + 1) % 10000 == 0:
            _log(f"  wrote {k + 1}/{len(grid.cells)} ({time.time() - t0:.0f}s)")
    if header_from is not None:
        _log(f"  INSI/ELEV copied from {header_from} for {n_hdr}/{len(grid.cells)} cells")
    return len(grid.cells)


def generate(cells: pd.DataFrame, start: date, end: date, out_dir: Path, cache_dir: Path, *,
             insi: str = "WSTA", header_from: Path | None = None, offline: bool = False,
             cache_also: list[Path] = (),
             allow_missing: bool = False, fill_gaps: int = 0, **fetch_kw) -> int:
    """Library entry point. Returns 0 on success, 2 if data are missing and nothing was written."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    grid = PowerGrid(cells, start, end)
    _log(f"{len(cells)} cells, {start}..{end} -> {len(grid.points['TMAX'])} MERRA-2 points, "
         f"{len(grid.points['SRAD'])} 1-deg SRAD points")
    for cd in [cache_dir, *cache_also]:
        st = grid.load_cache(Path(cd))
        _log(f"cache {cd}: read {st['files']} file(s)"
             + (f", skipped {st['legacy_skipped']} legacy index-format file(s)"
                if st["legacy_skipped"] else ""))
    left = grid.missing_jobs()
    if left and not offline:
        left = fetch_missing(grid, cache_dir, **fetch_kw)
    if left:
        npts = sum(len(grid.missing(p, y)) for p in PARAMS for y in grid.years)
        _log(f"** {len(left)} (tile, year, variable) block(s) / {npts} point-years missing"
             + (" (offline)" if offline else "") + ". **")
        for j in left[:10]:
            _log(f"   missing: {j[2]} {j[1]} tile {j[0]}")
        if not allow_missing:
            _log("Nothing written. Re-run the same command to resume (cache is kept), "
                 "or pass --allow-missing to write -99 for missing data.")
            return 2
    if fill_gaps:
        for p in PARAMS:
            n = fill_short_gaps(grid.values[p], fill_gaps)
            if n:
                _log(f"  {p}: interpolated {n} point-day(s) in gaps <= {fill_gaps} d")
    for p in PARAMS:
        used = sorted({grid.index[p][pt] for pt in grid.cell_point[p]})
        nn = int(np.isnan(grid.values[p][used]).sum())
        if nn:
            _log(f"  note: {p} has {nn} missing point-day(s) across {len(used)} grid points "
                 "(written as -99.0)")
    n = write_cells(grid, out_dir, insi=insi, header_from=header_from)
    _log(f"DONE: {n} .WTH written -> {out_dir}")
    return 0


def _parse_date(s: str, end: bool) -> date:
    if len(s) == 4 and s.isdigit():
        return date(int(s), 12, 31) if end else date(int(s), 1, 1)
    return date.fromisoformat(s)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tokki.weather.power",
                                 description="NASA POWER daily -> DSSAT .WTH per 5-arcmin cell.")
    ap.add_argument("--iso3", required=True, help="country code; picks default folders")
    ap.add_argument("--cells", help="csv/jsonl with cell5m,x,y[,elev] "
                    "(default DATA/<iso3>/inputs/spam-cells-<iso3>.csv)")
    ap.add_argument("--only", help="comma-separated cell5m ids to restrict the cell list")
    ap.add_argument("--start", required=True, help="first year (YYYY) or date (YYYY-MM-DD)")
    ap.add_argument("--end", required=True, help="last year (YYYY) or date (YYYY-MM-DD)")
    ap.add_argument("--set", dest="wset", help="weather set name (default <start>-<end>_<iso3>)")
    ap.add_argument("--out", help="output folder (default DATA/<iso3>/weather/<set>)")
    ap.add_argument("--cache", help="tile cache folder (default DATA/<iso3>/cache/power)")
    ap.add_argument("--cache-also", action="append", default=[], metavar="DIR",
                    help="extra cache folder to read (never written); repeatable")
    ap.add_argument("--insi", help="4-char station code for the header (default per country)")
    ap.add_argument("--header-from", help="copy INSI and ELEV from {cell5m}.WTH in this folder "
                    "where present (how the US set kept its station codes/elevations)")
    ap.add_argument("--offline", action="store_true", help="use the cache only, never call POWER")
    ap.add_argument("--allow-missing", action="store_true",
                    help="write files even if some data are missing (as -99.0)")
    ap.add_argument("--fill-gaps", type=int, default=0, metavar="DAYS",
                    help="linearly interpolate interior gaps up to DAYS long (default 0 = off)")
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--rate", type=float, default=2.0, help="max requests/second (default 2)")
    ap.add_argument("--passes", type=int, default=3, help="fetch passes before giving up")
    ap.add_argument("--pass-wait", type=float, default=120.0, help="seconds between passes")
    a = ap.parse_args(argv)

    iso3 = a.iso3.lower()
    start, end = _parse_date(a.start, False), _parse_date(a.end, True)
    cells_path = Path(a.cells) if a.cells else paths.inputs(iso3) / f"spam-cells-{iso3}.csv"
    only = [int(c) for c in a.only.split(",")] if a.only else None
    cells = read_cells(cells_path, only=only)
    if cells.empty:
        _log(f"no cells selected from {cells_path}")
        return 1
    wset = a.wset or f"{a.start[:4]}-{a.end[:4]}_{iso3}"
    out = Path(a.out) if a.out else paths.weather(iso3, wset)
    cache = Path(a.cache) if a.cache else paths.cache(iso3) / "power"
    return generate(cells, start, end, out, cache,
                    insi=(a.insi or default_insi(iso3)),
                    header_from=Path(a.header_from) if a.header_from else None,
                    offline=a.offline, cache_also=[Path(c) for c in a.cache_also],
                    allow_missing=a.allow_missing, fill_gaps=a.fill_gaps,
                    workers=a.workers, rate=a.rate, passes=a.passes, pass_wait=a.pass_wait)


if __name__ == "__main__":
    sys.exit(main())
