"""Fit the sowing-date scan (plantingScan) for Mato Grosso soybean against observed sowing progress.

    python countries/bra/analysis/sowing_fit.py <weather_dir> <progress_csv> <out_dir> [--cells 1500]

Replicates ScanningPlantingDates (engine) in numpy for a grid of criteria, over an area-weighted
sample of MT soybean cells, and builds the simulated share of area sown by day of year for each
sowing year. Compares with observed % sown (IMEA/CONAB weekly progress: columns season, date,
pct_sown, source) as the simulated %-sown on each observed date, and the dates of 50% sown.

Outputs (out_dir): sim_progress.csv (set, year, doy, pct), fit_by_set.csv, fit_dates.csv.
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from tokki import paths

MEDIAN = 288   # unit-information plantingDate for every MT soybean entry
TMIN = 10      # built-in soybean gate
SPELL = 7      # built-in max dry spell
NDAYS = 10     # built-in onset window
AHEAD = 30     # built-in false-start look-ahead

GRID = {
    "preWetRainfallMm": [0, 30, 45, 60, 80, 100],
    "preWetStartDoy": [244, 258],
    "onsetRainfallMm": [25, 40],
    "dryDayMm": [1.0, 2.5],
    "windowHalfDays": [30, 45],
}


def load_wth(path):
    d = pd.read_csv(path, sep=r"\s+", skiprows=4, names=["D", "S", "TX", "TN", "R"])
    return d.D.values.astype(int), d.R.values.astype(float), d.TN.values.astype(float)


def scan_cell(D, R, TN, years, p):
    """Sowing DOY per year for one cell; mirrors ScanningPlantingDates.findOnsetDate."""
    n = len(D)
    C = np.concatenate([[0.0], np.cumsum(R)])                     # C[i] = sum R[:i]
    onset = C[np.minimum(np.arange(n) + NDAYS, n)] - C[:n]        # R[i : i+NDAYS]
    dry = R < p["dryDayMm"]
    run = np.zeros(n, int)                                        # dry run ending at i
    for i in range(n):
        run[i] = run[i - 1] + 1 if dry[i] and i else int(dry[i])
    # longest dry run inside (i+1 .. i+AHEAD): a run ending at i+k counts at most k days
    worst = np.zeros(n, int)
    for k in range(1, AHEAD + 1):
        j = np.minimum(np.arange(n) + k, n - 1)
        valid = np.arange(n) + k < n
        worst = np.maximum(worst, np.where(valid, np.minimum(run[j], k), 0))
    false_start = worst > SPELL
    yr = D // 1000
    doy = D % 1000
    out = {}
    half = p["windowHalfDays"]
    for y in years:
        c = np.searchsorted(D, y * 1000 + MEDIAN)
        idx = np.arange(max(0, c - half), min(n - 1, c + half) + 1)
        idx = idx[yr[idx] == y]
        ok = (TN[idx] >= TMIN) & (onset[idx] >= p["onsetRainfallMm"] - 1e-6) & ~false_start[idx]
        if p["preWetRainfallMm"] > 0:
            s = np.searchsorted(D, y * 1000 + p["preWetStartDoy"])   # candidates are after the start
            ok &= (C[idx] - C[s]) >= p["preWetRainfallMm"] - 1e-6
        hit = idx[ok]
        if len(hit):
            out[y] = int(doy[hit[0]])
        else:                                                     # fallback: max 5-day rain
            r5 = C[np.minimum(idx + 5, n)] - C[idx]
            out[y] = int(doy[idx[np.argmax(r5)]])
    return out


def _work(args):
    wdir, cell, years, sets = args
    D, R, TN = load_wth(os.path.join(wdir, f"{cell}.WTH"))
    return cell, [scan_cell(D, R, TN, years, p) for p in sets]


def mt_cells(n, seed=1):
    reg = pd.read_csv(paths.DATA / "bra/inputs/cell-region.csv").set_index("cell5m").adm1
    rows = []
    for line in open(paths.DATA / "bra/inputs/unit-information-brazil-bra.jsonl"):
        u = json.loads(line)
        if reg.get(u["cell5m"]) == "MT":
            a = sum(c["area"] for c in u["crops"] if c["code"] == "SB")
            if a > 0:
                rows.append((u["cell5m"], a))
    df = pd.DataFrame(rows, columns=["cell", "area"])
    if n and n < len(df):
        df = df.sample(n, weights="area", random_state=seed).assign(area=1.0)   # weighted draw, equal weights
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("weather_dir")
    ap.add_argument("progress_csv")
    ap.add_argument("out_dir")
    ap.add_argument("--cells", type=int, default=1500)
    ap.add_argument("--years", default="1995-2025")
    a = ap.parse_args()
    y0, y1 = map(int, a.years.split("-"))
    years = list(range(y0, y1 + 1))
    keys = list(GRID)
    sets = [dict(zip(keys, v)) for v in itertools.product(*GRID.values())]
    sets = [s for s in sets if s["preWetRainfallMm"] > 0 or s["preWetStartDoy"] == 244]  # start irrelevant when off
    cells = mt_cells(a.cells)
    os.makedirs(a.out_dir, exist_ok=True)

    with ProcessPoolExecutor(max_workers=min(os.cpu_count() or 4, 48)) as ex:
        res = list(ex.map(_work, [(a.weather_dir, c, years, sets) for c in cells.cell], chunksize=8))
    w = dict(zip(cells.cell, cells.area))

    # simulated cumulative % sown by DOY
    doys = np.arange(240, 340)
    sim = []
    for k in range(len(sets)):
        for y in years:
            dd = np.array([r[k][y] for _, r in res])
            ww = np.array([w[c] for c, _ in res])
            pct = [(ww * (dd <= d)).sum() / ww.sum() * 100 for d in doys]
            sim += [(k, y, int(d), p) for d, p in zip(doys, pct)]
    sim = pd.DataFrame(sim, columns=["set", "year", "doy", "pct"])
    sim.to_csv(os.path.join(a.out_dir, "sim_progress.csv"), index=False)

    obs = pd.read_csv(a.progress_csv, parse_dates=["date"])
    obs["year"] = obs.season.str[:4].astype(int)
    obs["doy"] = obs.date.dt.day_of_year
    obs = obs[obs.year.isin(years) & (obs.date.dt.year == obs.year)]   # sowing-year dates only
    obs = obs.groupby(["year", "doy"], as_index=False).pct_sown.mean()

    def d50(df, col):
        out = {}
        for y, g in df.groupby("year"):
            g = g.sort_values("doy")
            if g[col].max() >= 50 and g[col].min() <= 50:
                out[y] = float(np.interp(50, g[col].values, g.doy.values))
        return pd.Series(out)

    o50 = d50(obs, "pct_sown")
    fits, dates = [], []
    for k, s in enumerate(sets):
        sk = sim[sim.set == k]
        m = obs.merge(sk, on=["year", "doy"])
        s50 = d50(sk, "pct").reindex(o50.index)
        both = o50.dropna().index.intersection(s50.dropna().index)
        e = s50[both] - o50[both]
        fits.append({**s, "set": k, "n_obs": len(m),
                     "rmse_pct": float(np.sqrt(((m.pct - m.pct_sown) ** 2).mean())),
                     "n_years50": len(both), "bias_d50": float(e.mean()), "rmse_d50": float(np.sqrt((e ** 2).mean())),
                     "r_d50": float(np.corrcoef(s50[both], o50[both])[0, 1]) if len(both) > 2 else np.nan})
        dates += [{"set": k, "year": y, "obs_d50": o50.get(y), "sim_d50": s50.get(y)} for y in both]
    f = pd.DataFrame(fits).sort_values("rmse_pct")
    f.to_csv(os.path.join(a.out_dir, "fit_by_set.csv"), index=False)
    pd.DataFrame(dates).to_csv(os.path.join(a.out_dir, "fit_dates.csv"), index=False)
    print(f.head(12).round(2).to_string(index=False))


if __name__ == "__main__":
    main()
