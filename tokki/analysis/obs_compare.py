#!/usr/bin/env python3
"""Compare a Tokki run with official subnational yield statistics (any country).

    python -m tokki.analysis.obs_compare <run-folder|csv> --country countries/bra/analysis/obs.yml
        [--out DIR] [--calib 2005-2019] [--holdout 2020-2024] [--cells cells.txt]
        [--detrend-to 2020 [--trend-years 1995-2024]]

Observed-yield schema (one parquet per country, built by countries/<iso3>/analysis/obs_*.py):
    iso3, admin1_id, admin_id, admin_name, crop, slot, harvest_year,
    area_harv_ha, prod_t, yield_rep_kg_ha, moisture, obs_kg_ha_dry
``obs_kg_ha_dry`` = production / harvested area x (1 - standard moisture), to match DSSAT HWAH.

Country YAML (paths relative to the data root unless absolute):
    obs: bra/raw/obs/obs_bra_muni.parquet
    admin: {shp: bra/raw/geo/BR_Municipios_2022.shp, id: CD_MUN, admin1_chars: 2}
    slots: {SB: [SB], MZ: [MZ], MZ2: [MZ2], MZ_ALL: [MZ, MZ2]}   # obs slot -> simulated CropSlots

Simulated side: failed seasons (HWAH = 0) are kept as zero yield (crop failure), not dropped.
Seasons are matched on harvest year = sowing year + 1 when sown after day 180 (crosses
1 January), else the sowing year. Cells are assigned to admin units by cell centre; each admin
unit's simulated yield is the MapSPAM-area-weighted mean of its cells. Admin1 and national
values weight admin units by observed harvested area for both sides, over admin units present
on both sides, so the two series cover the same places.

Technology trend (--detrend-to YEAR): the model has no technology trend, so observed yields are
expressed at the technology level of YEAR before comparison. Per country (iso3) and obs slot, a linear
trend is fitted to the national harvested-area-weighted observed yield over --trend-years, and every
admin-unit value is multiplied by T(YEAR) / T(year). Ratios keep each year's relative anomaly, so
anomaly r and tercile hits change only marginally; level bias then reads as bias at YEAR technology.
The factors are written to trend.csv, and the unscaled statistics are kept as obs_raw.

RDA tercile scoring (tokki.analysis.rda_tercile): rda_hit is the national hit rate with RDA's z-score
against an Olympic 5-year baseline on the raw statistics; rda_hit_trend adds the observed technology trend
to the simulated series (fitted on earlier years only); rda_chance is the chance hit rate. Years are scored
using every earlier year of the series, so a period's first years use years before the period.

Outputs in --out (default <run>/analysis-obs): admin.parquet, admin1.parquet, national.parquet,
summary.csv (per slot x period: level bias, RRMSE, detrended anomaly r, tercile hit rate on detrended
anomalies with the period's own terciles, RDA hit rates). For RDA scores by admin level run
python -m tokki.analysis.rda_tercile <out>.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import yaml

from tokki import paths
from tokki.analysis import rda_tercile
from tokki.analysis.aggregate import assign_cells
from tokki.analysis.results import cell_lonlat, default_analysis_dir, find_result_csv


def _p(s: str) -> Path:
    p = Path(s)
    return p if p.is_absolute() else paths.DATA / p


def load_sim(run, cells=None) -> pd.DataFrame:
    csv = find_result_csv(run)
    d = pd.read_csv(csv, usecols=["SoilProfileID", "CropSlot", "PDAT", "HWAH", "Area_ha"])
    d["cell"] = d.SoilProfileID.str.extract(r"(\d+)$")[0].astype("int64")
    if cells is not None:
        d = d[d.cell.isin(cells)]
    d = d[(d.HWAH >= 0) & (d.Area_ha > 0) & (d.PDAT > 0)].copy()
    sow_y, doy = d.PDAT // 1000, d.PDAT % 1000
    d["harvest_year"] = (sow_y + (doy > 180)).astype(int)
    d["lon"], d["lat"] = cell_lonlat(d.cell)
    return d.drop(columns=["SoilProfileID"])


def detrend(obs: pd.DataFrame, ref: int, years: tuple[int, int]):
    """Scale observed yields to the technology level of ``ref`` (see module docstring).

    One trend per country and slot: a multi-country file (e.g. FAOSTAT) must not pool countries."""
    obs, rows = obs.copy(), []
    for (iso3, slot), o in obs.groupby(["iso3", "slot"]):
        n = o[o.harvest_year.between(*years)].assign(w=lambda x: x.obs_kg_ha_dry * x.area_harv_ha)
        n = n.groupby("harvest_year")[["w", "area_harv_ha"]].sum()
        b, c = np.polyfit(n.index.values, (n.w / n.area_harv_ha).values, 1)
        t_ref = b * ref + c
        m = (obs.iso3 == iso3) & (obs.slot == slot)
        obs.loc[m, "obs_kg_ha_dry"] *= t_ref / (b * obs.loc[m, "harvest_year"] + c)
        rows.append({"iso3": iso3, "slot": slot, "ref_year": ref, "years": f"{years[0]}-{years[1]}", "n_years": len(n),
                     "slope_kg_ha_yr": b, "t_ref_kg_ha": t_ref, "pct_per_year": 100 * b / t_ref})
    return obs, pd.DataFrame(rows)


def anomaly(y, t):
    y, t = np.asarray(y, float), np.asarray(t, float)
    fit = np.polyval(np.polyfit(t, y, 1), t)
    return 100 * (y - fit) / fit


def series_skill(s: pd.DataFrame) -> dict:
    """s: one slot's national series with sim, obs, harvest_year."""
    s = s.sort_values("harvest_year")
    out = {"years": len(s), "obs_mean": s.obs.mean(), "sim_mean": s.sim.mean(),
           "bias_pct": 100 * (s.sim.mean() / s.obs.mean() - 1)}
    if len(s) >= 8:
        a_s, a_o = anomaly(s.sim, s.harvest_year), anomaly(s.obs, s.harvest_year)
        out["anom_r"] = float(np.corrcoef(a_s, a_o)[0, 1])
        q = lambda x: np.digitize(x, np.quantile(x, [1 / 3, 2 / 3]))  # noqa: E731
        out["tercile_hit"] = float((q(a_s) == q(a_o)).mean())
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run")
    ap.add_argument("--country", required=True)
    ap.add_argument("--out")
    ap.add_argument("--calib", default="2005-2019")
    ap.add_argument("--holdout", default="2020-2024")
    ap.add_argument("--cells", help="text file of cell ids (calibration subset)")
    ap.add_argument("--detrend-to", type=int, help="express observed yields at this year's technology")
    ap.add_argument("--trend-years", default="1995-2024")
    a = ap.parse_args(argv)
    cfg = yaml.safe_load(Path(a.country).read_text())
    out = Path(a.out) if a.out else default_analysis_dir(a.run).with_name("analysis-obs")
    out.mkdir(parents=True, exist_ok=True)
    periods = {"calib": tuple(map(int, a.calib.split("-"))),
               "holdout": tuple(map(int, a.holdout.split("-")))}

    cells = set(int(x) for x in Path(a.cells).read_text().split()) if a.cells else None
    sim = load_sim(a.run, cells)
    adm = gpd.read_file(_p(cfg["admin"]["shp"]))
    idc = cfg["admin"]["id"]
    adm["admin_id"] = adm[idc].astype(str)
    sim, info = assign_cells(sim, adm, ["admin_id"])
    obs = pd.read_parquet(_p(cfg["obs"]))
    # keep the countries this run covers (a multi-country file such as FAOSTAT holds others too)
    countries = obs.loc[obs.admin_id.astype(str).isin(sim.admin_id.unique()), "iso3"].unique()
    obs = obs[obs.iso3.isin(countries)].copy()
    obs["obs_kg_ha_raw"] = obs.obs_kg_ha_dry
    trend = None
    if a.detrend_to:
        obs, trend = detrend(obs, a.detrend_to, tuple(map(int, a.trend_years.split("-"))))
        trend.to_csv(out / "trend.csv", index=False)
    n1 = cfg["admin"].get("admin1_chars", 2)

    rows = []
    for oslot, sslots in cfg["slots"].items():
        s = sim[sim.CropSlot.isin(sslots)].assign(yw=lambda x: x.HWAH * x.Area_ha)
        g = s.groupby(["admin_id", "harvest_year"]).agg(yw=("yw", "sum"), sim_area_ha=("Area_ha", "sum"),
                                                        n_cells=("cell", "nunique"))
        # a cell with several slots of one obs slot counts its area once per slot: fine for
        # weighting because every slot's seasons are present each year
        g["sim"] = g.yw / g.sim_area_ha
        o = obs[obs.slot == oslot][["admin_id", "admin_name", "harvest_year", "area_harv_ha", "obs_kg_ha_dry",
                                    "obs_kg_ha_raw"]].rename(columns={"obs_kg_ha_dry": "obs", "obs_kg_ha_raw": "obs_raw"})
        m = o.merge(g.reset_index().drop(columns="yw"), on=["admin_id", "harvest_year"], how="inner")
        m["slot"] = oslot
        rows.append(m)
    cmp = pd.concat(rows, ignore_index=True)
    cmp["admin1_id"] = cmp.admin_id.str[:n1]
    cmp.to_parquet(out / "admin.parquet", index=False)

    def wavg(df, keys):
        w = df.assign(sw=df.sim * df.area_harv_ha, ow=df.obs * df.area_harv_ha, rw=df.obs_raw * df.area_harv_ha)
        r = w.groupby(keys)[["sw", "ow", "rw", "area_harv_ha"]].sum()
        r["sim"], r["obs"], r["obs_raw"] = r.sw / r.area_harv_ha, r.ow / r.area_harv_ha, r.rw / r.area_harv_ha
        return r.drop(columns=["sw", "ow", "rw"]).reset_index()

    a1 = wavg(cmp, ["slot", "admin1_id", "harvest_year"])
    nat = wavg(cmp, ["slot", "harvest_year"])
    a1.to_parquet(out / "admin1.parquet", index=False)
    nat.to_parquet(out / "national.parquet", index=False)

    summ = []
    for slot in cfg["slots"]:
        ns = nat[nat.slot == slot].set_index("harvest_year").sort_index()
        rda = {v: rda_tercile.score(ns.sim, ns.obs_raw, trend=v == "trend", min_years=1) for v in ("raw", "trend")}
        for pname, (y0, y1) in [("all", (0, 9999))] + list(periods.items()):
            n = nat[(nat.slot == slot) & nat.harvest_year.between(y0, y1)]
            if n.empty:
                continue
            c = cmp[(cmp.slot == slot) & cmp.harvest_year.between(y0, y1)]
            rr = np.sqrt(np.average((c.sim - c.obs) ** 2, weights=c.area_harv_ha)) / \
                np.average(c.obs, weights=c.area_harv_ha) * 100
            row = {"slot": slot, "period": pname, **series_skill(n), "admin_rrmse_pct": rr,
                   "admin_years": len(c)}
            for v, r in rda.items():
                hy = {y: h for y, h in (r["hits_by_year"] if r else {}).items() if y0 <= y <= y1}
                row["rda_hit" + ("_trend" if v == "trend" else "")] = np.mean(list(hy.values())) if hy else np.nan
            row["rda_years"] = len(hy)
            if pname == "all" and rda["raw"]:
                row["rda_chance"] = rda["raw"]["chance"]
            if pname == "all":   # admin1 anomaly r (>=10 years), area-weighted median-ish summary
                rs, ws = [], []
                for _, d in a1[a1.slot == slot].groupby("admin1_id"):
                    if len(d) >= 10 and d.sim.std() > 0:
                        rs.append(np.corrcoef(anomaly(d.sim, d.harvest_year),
                                              anomaly(d.obs, d.harvest_year))[0, 1])
                        ws.append(d.area_harv_ha.mean())
                if rs:
                    row["admin1_anom_r_median"] = float(np.median(rs))
                    row["admin1_n"] = len(rs)
            summ.append(row)
    summ = pd.DataFrame(summ)
    summ.to_csv(out / "summary.csv", index=False)
    (out / "qc.json").write_text(json.dumps({"run": str(find_result_csv(a.run)), "join": info,
                                             "periods": periods, "detrend_to": a.detrend_to,
                                             "trend_years": a.trend_years if a.detrend_to else None},
                                            indent=1))
    if trend is not None:
        print("observed trend (%/yr of the reference-year level):",
              {f"{r.iso3}:{r.slot}": round(r.pct_per_year, 2) for r in trend.itertuples()})
    pd.set_option("display.width", 200)
    print(f"cells matched to admin units: {info['cells_matched']:,}/{info['cells']:,}")
    print(summ.round(2).to_string(index=False))
    print("->", out)


if __name__ == "__main__":
    main()
