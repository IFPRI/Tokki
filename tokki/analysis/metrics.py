"""Observed-vs-simulated skill metrics."""
from __future__ import annotations

import numpy as np
import pandas as pd

METRIC_COLS = ["n", "obs_mean", "sim_mean", "bias_ME", "MAE", "RMSE", "RRMSE_pct",
               "r", "R2", "slope", "intercept"]


def skill(sim, obs) -> pd.Series:
    """n, means, bias (sim-obs), MAE, RMSE, RRMSE %, Pearson r, R2 (= r^2), and
    the OLS line sim = slope*obs + intercept."""
    s, o = np.asarray(sim, float), np.asarray(obs, float)
    n = len(s)
    err = s - o
    obar = float(o.mean()) if n else np.nan
    rmse = float(np.sqrt(np.mean(err ** 2))) if n else np.nan
    r = float(np.corrcoef(s, o)[0, 1]) if n > 1 and s.std() > 0 and o.std() > 0 else np.nan
    slope, icpt = np.polyfit(o, s, 1) if n > 1 else (np.nan, np.nan)
    return pd.Series({
        "n": n, "obs_mean": obar, "sim_mean": float(s.mean()) if n else np.nan,
        "bias_ME": float(err.mean()) if n else np.nan,
        "MAE": float(np.abs(err).mean()) if n else np.nan,
        "RMSE": rmse, "RRMSE_pct": rmse / obar * 100 if obar else np.nan,
        "r": r, "R2": r ** 2 if r == r else np.nan,
        "slope": float(slope), "intercept": float(icpt),
    })


def metrics_table(cmp: pd.DataFrame, level: str, crop_col: str = "CropCode",
                  year_col: str = "WYEAR", sim: str = "sim_kg_ha_dry",
                  obs: str = "obs_kg_ha_dry", crops=None) -> pd.DataFrame:
    """Skill per crop x year plus a pooled ``"ALL"`` row per crop.

    Columns: level, <crop_col>, <year_col>, then METRIC_COLS.
    """
    rows = []
    for crop in (crops or sorted(cmp[crop_col].unique())):
        sub = cmp[cmp[crop_col] == crop]
        for yr in sorted(sub[year_col].unique()):
            d = sub[sub[year_col] == yr]
            rows.append({"level": level, crop_col: crop, year_col: yr, **skill(d[sim], d[obs])})
        rows.append({"level": level, crop_col: crop, year_col: "ALL", **skill(sub[sim], sub[obs])})
    return pd.DataFrame(rows, columns=["level", crop_col, year_col] + METRIC_COLS)


def area_weighted_bias_pct(cmp: pd.DataFrame, sim: str = "sim_kg_ha_dry",
                           obs: str = "obs_kg_ha_dry", weight: str = "area_ha") -> float:
    """Bias of the area-weighted means, % of observed (production-weighted view)."""
    o = np.average(cmp[obs], weights=cmp[weight])
    s = np.average(cmp[sim], weights=cmp[weight])
    return (s - o) / o * 100
