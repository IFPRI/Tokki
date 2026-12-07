#!/usr/bin/env python3
"""Tercile calls and hit rates the way RDA scores them: a z-score against an Olympic 5-year baseline.

For year t, with y the yield series:
    base_t = mean of y[t-5..t-1] after dropping the highest and the lowest value (Olympic mean)
    sd_t   = standard deviation (ddof=1) of the same five values
    z_t    = (y_t - base_t) / sd_t
    call   = below if z_t < -0.4307, above if z_t > +0.4307, else normal (+/-0.4307 splits a normal into thirds)
No detrending inside the five-year window. A year whose five previous values are all equal (SD 0, e.g. repeated
small-area statistics) has no z and is skipped. Observed and simulated series are each scored against their own
baseline and SD, and a year counts only when all five previous years exist on its own side.

Technology trend (``trend=True``): the Olympic baseline sits about three years back, so an observed series that
rises with technology lands in "above" more often than in "below"; the model has no technology trend. With
the trend option the simulated values of t-5..t are multiplied by (a + b*s) / (a + b*t), where a + b*s is a
linear trend fitted to the OBSERVED series using only years before t (no look-ahead; at least 5 years).

Classes are not equally frequent under fixed cut points, so the chance hit rate is
sum_k p_obs(k) * p_sim(k) rather than 1/3; ``score`` reports it.

    python -m tokki.analysis.rda_tercile <analysis-obs dir> [--min-years 10] [--out rda.csv]

reads national/admin1/admin parquet written by tokki.analysis.obs_compare and writes, per slot and level
(national, admin1, admin), the hit rate for the model as is (variant raw) and with the trend (variant trend).
Admin1 and admin values are means over units weighted by mean observed harvested area, over units with at
least --min-years scored years. Observed yields are the raw statistics: column obs_raw when present, else
the trend-scaled obs divided back with trend.csv, else obs as is (no --detrend-to used).
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

Z = 0.4307
BELOW, NORMAL, ABOVE = 0, 1, 2

Adjust = Callable[[int], "Callable[[int], float] | None"]


def olympic(values) -> float:
    """Mean of five values without the highest and the lowest."""
    v = np.sort(np.asarray(values, float))
    if len(v) != 5:
        raise ValueError("the Olympic baseline needs exactly 5 values")
    return float(v[1:4].mean())


def call(z: float) -> int:
    return BELOW if z < -Z else ABOVE if z > Z else NORMAL


def trend_adjuster(obs: pd.Series, min_years: int = 5) -> Adjust:
    """adj(t) -> f(s) = (a + b*s) / (a + b*t) from a linear fit to ``obs`` (indexed by year) before t."""
    obs = obs.dropna().sort_index()

    def adj(t: int):
        h = obs[obs.index < t]
        if len(h) < min_years:
            return None
        b, a = np.polyfit(h.index.values.astype(float), h.values.astype(float), 1)
        return lambda s: (a + b * s) / (a + b * t)
    return adj


def classes(y: pd.Series, adjust: Adjust | None = None) -> pd.Series:
    """Call per year (0 below, 1 normal, 2 above) for every year with five previous years."""
    d = dict(zip(y.index.astype(int), y.values.astype(float)))
    out = {}
    for t in sorted(d):
        prev = [t - k for k in range(1, 6)]
        if any(s not in d for s in prev):
            continue
        f = adjust(t) if adjust else (lambda s: 1.0)
        if f is None:
            continue
        p = np.array([d[s] * f(s) for s in prev])
        sd = p.std(ddof=1)
        if not sd > 1e-9 * abs(p.mean()):   # flat five years (repeated statistics): no z, skip the year
            continue
        out[t] = call((d[t] * f(t) - olympic(p)) / sd)
    return pd.Series(out, dtype=float)


def score(sim: pd.Series, obs: pd.Series, trend: bool = False, trend_obs: pd.Series | None = None,
          min_years: int = 10) -> dict | None:
    """Hit rate of simulated vs observed calls over the years both sides can score.

    trend_obs: observed series to fit the trend on (default ``obs``; pass the national series to apply a
    national trend to every admin unit)."""
    adj = trend_adjuster(obs if trend_obs is None else trend_obs) if trend else None
    cs, co = classes(sim, adj), classes(obs)
    yrs = cs.index.intersection(co.index)
    if len(yrs) < min_years:
        return None
    s, o = cs[yrs].values, co[yrs].values
    p = lambda x, k: float((x == k).mean())  # noqa: E731
    return {"years": len(yrs), "first": int(yrs.min()), "last": int(yrs.max()), "hit": float((s == o).mean()),
            "chance": sum(p(o, k) * p(s, k) for k in (BELOW, NORMAL, ABOVE)),
            "adjacent": float((np.abs(s - o) == 1).mean()), "opposite": float((np.abs(s - o) == 2).mean()),
            **{f"obs_{n}": p(o, k) for k, n in ((BELOW, "below"), (ABOVE, "above"))},
            **{f"sim_{n}": p(s, k) for k, n in ((BELOW, "below"), (ABOVE, "above"))},
            "hits_by_year": dict(zip(map(int, yrs), map(bool, s == o)))}


def classify_forecast(history: pd.Series, members, season: int, adjust: Adjust | None = None) -> dict:
    """Call each forecast member for ``season`` against the Olympic baseline and SD of the five previous
    simulated seasons in ``history`` (indexed by year). ``adjust``: trend_adjuster(...) or None."""
    prev = [season - k for k in range(5, 0, -1)]
    missing = [s for s in prev if s not in history.index]
    if missing:
        raise ValueError(f"history lacks {missing}")
    f = adjust(season) if adjust else (lambda s: 1.0)
    if f is None:
        raise ValueError("not enough observed years before the season to fit the trend")
    p = np.array([float(history[s]) * f(s) for s in prev])
    base, sd = olympic(p), float(p.std(ddof=1))
    m = np.asarray(members, float) * f(season)
    z = (m - base) / sd
    return {"baseline_years": [prev[0], prev[-1]], "olympic_baseline": round(base), "sd": round(sd),
            "normal_band": [round(base - Z * sd), round(base + Z * sd)], "median_z": round(float(np.median(z)), 2),
            "median_vs_baseline_pct": round(100 * (float(np.median(m)) / base - 1), 1),
            "p_below": round(float((z < -Z).mean()), 2), "p_normal": round(float((np.abs(z) <= Z).mean()), 2),
            "p_above": round(float((z > Z).mean()), 2)}


# ---- analysis-obs directories (tokki.analysis.obs_compare) ------------------------------------------

def _raw_obs(df: pd.DataFrame, trend: pd.DataFrame | None) -> pd.Series:
    if "obs_raw" in df:
        return df.obs_raw
    if trend is None:
        return df.obs
    if trend.slot.duplicated().any():
        raise ValueError("trend.csv has several countries per slot; re-run obs_compare to get obs_raw")
    t = trend.set_index("slot")
    b = df.slot.map(t.slope_kg_ha_yr)
    ref = df.slot.map(t.t_ref_kg_ha)
    ref_year = df.slot.map(t.ref_year)
    return df.obs * (b * df.harvest_year + ref - b * ref_year) / ref


def load_levels(d: Path) -> dict[str, pd.DataFrame]:
    """national / admin1 / admin tables of an analysis-obs directory, with obs = raw statistics."""
    tr = pd.read_csv(d / "trend.csv") if (d / "trend.csv").exists() else None
    out = {}
    for lev, f, col in (("national", "national.parquet", None), ("admin1", "admin1.parquet", "admin1_id"),
                        ("admin", "admin.parquet", "admin_id")):
        x = pd.read_parquet(d / f)
        x["obs"] = _raw_obs(x, tr)
        x["unit"] = "ALL" if col is None else x[col].astype(str)
        out[lev] = x[["slot", "unit", "harvest_year", "sim", "obs", "area_harv_ha"]]
    return out


def score_levels(levels: dict[str, pd.DataFrame], min_years: int = 10) -> pd.DataFrame:
    rows = []
    for slot in levels["national"].slot.unique():
        nat = levels["national"].query("slot == @slot").set_index("harvest_year")
        for variant, trend in (("raw", False), ("trend", True)):
            for lev, df in levels.items():
                df = df[df.slot == slot]
                if lev != "national" and df.unit.nunique() < 2:
                    continue   # national statistics only
                res, w = [], []
                for _, g in df.groupby("unit"):
                    g = g.set_index("harvest_year").sort_index()
                    if not g.sim.mean() > 0:
                        continue
                    r = score(g.sim, g.obs, trend, nat.obs, min_years)
                    if r:
                        res.append(r)
                        w.append(g.area_harv_ha.mean())
                if not res:
                    continue
                q = pd.DataFrame(res).drop(columns="hits_by_year")
                w = np.array(w)
                row = {"slot": slot, "level": lev, "variant": variant, "units": len(q),
                       "units_all": df.unit.nunique()}
                for c in ("hit", "chance", "adjacent", "opposite", "obs_below", "obs_above", "sim_below", "sim_above"):
                    row[c] = float(np.average(q[c], weights=w))
                hh = np.array([np.mean([v for y, v in r["hits_by_year"].items() if y >= 2020])
                               if any(y >= 2020 for y in r["hits_by_year"]) else np.nan for r in res], float)
                m = ~np.isnan(hh)
                row["hit_2020_on"] = float(np.average(hh[m], weights=w[m])) if m.any() else np.nan
                row["years"] = int(q.years.median()) if lev != "national" else int(q.years.iloc[0])
                rows.append(row)
    return pd.DataFrame(rows)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("analysis_dir")
    ap.add_argument("--min-years", type=int, default=10)
    ap.add_argument("--out", help="default <analysis_dir>/rda.csv")
    a = ap.parse_args(argv)
    d = Path(a.analysis_dir)
    t = score_levels(load_levels(d), a.min_years)
    out = Path(a.out) if a.out else d / "rda.csv"
    t.to_csv(out, index=False)
    pd.set_option("display.width", 200)
    print(t[["slot", "level", "variant", "units", "years", "hit", "chance", "hit_2020_on", "obs_above", "sim_above"]]
          .round(3).to_string(index=False))
    print("->", out)


if __name__ == "__main__":
    main()
