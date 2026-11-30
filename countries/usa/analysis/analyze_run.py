#!/usr/bin/env python3
"""US results analysis: Tokki run vs USDA NASS county/state yields.

QC -> cell-to-county join -> area-weighted aggregation -> NASS comparison ->
metrics -> figures -> report.html (the old step1..step6 pipeline in one go).

Usage:
    python countries/usa/analysis/analyze_run.py <run-folder | result.csv>
        [--out DIR]          default <run-folder>/analysis
        [--nass-dir DIR]     NASS cache folder (default DATA/usa/cache/nass)
        [--no-fetch]         never call the NASS API; use the cache only
        [--no-figures] [--no-report]

Outputs (in --out):
    qc.json                                  load/QC/join counts
    sim_county.parquet, sim_state.parquet    area-weighted simulated yield, all years
    county_comparison.csv/.parquet           sim vs NASS per FIPS x crop x year
    state_comparison.csv/.parquet            sim vs NASS per state x crop x year
    metrics_summary.csv                      skill per level x crop x year (+ ALL)
    figs/                                    scatter, national time series, bias map
    report.html                              self-contained summary page

Yields are kg/ha dry matter. Crop slots of the same crop (e.g. MZ and MZ2) are
pooled per county, area-weighted, because NASS reports one corn yield.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import geopandas as gpd
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))  # sibling modules
import nass  # noqa: E402
from tokki import paths  # noqa: E402
from tokki.analysis import aggregate, figures, metrics, results  # noqa: E402

COUNTY_SHP = paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp"
NON_CONUS = ["02", "15", "60", "66", "69", "72", "78"]
CROPS = ["MZ", "SB"]

COUNTY_KEYS = ["FIPS", "STUSPS", "county", "CropCode", "WYEAR"]
STATE_KEYS = ["STUSPS", "CropCode", "WYEAR"]
CMP_TAIL = ["sim_kg_ha_dry", "obs_kg_ha_dry", "area_ha", "n_pixels"]


def counties() -> gpd.GeoDataFrame:
    g = gpd.read_file(COUNTY_SHP)[["STATEFP", "GEOID", "STUSPS", "NAME", "geometry"]]
    g = g.rename(columns={"GEOID": "FIPS", "NAME": "county"})
    return g[g.STATEFP.astype(int) <= 56]          # 50 states + DC


def run(src, out=None, nass_dir=nass.DEFAULT_CACHE, allow_fetch=True,
        make_figures=True, make_report=True) -> Path:
    out = Path(out) if out else results.default_analysis_dir(src)
    out.mkdir(parents=True, exist_ok=True)

    # 1. load + QC
    df, qc = results.load_result(src, crops=CROPS)
    print(f"[1] {qc['source']}: {qc['rows_total']:,} rows, kept {qc['rows_kept']:,} "
          f"({qc['cells']:,} cells, {qc['years'][0]}-{qc['years'][1]})")

    # 2. cell -> county
    cty = counties()
    df, j = aggregate.assign_cells(df, cty, ["FIPS", "STUSPS", "county"])
    qc["county_join"] = j
    print(f"[2] cells matched to counties: {j['cells_matched']:,}/{j['cells']:,}; "
          f"rows {j['rows_before']:,} -> {j['rows_after']:,}")

    # 3. area-weighted aggregation
    sim_c = aggregate.area_weighted(df, COUNTY_KEYS)
    sim_s = aggregate.area_weighted(df, STATE_KEYS)
    sim_c.to_parquet(out / "sim_county.parquet")
    sim_s.to_parquet(out / "sim_state.parquet")
    print(f"[3] county x crop x year: {len(sim_c):,}; state x crop x year: {len(sim_s):,}")

    # 4-5. NASS + comparison + metrics
    years = sorted(df.WYEAR.unique())
    tables, cmps = [], {}
    for level, sim, keys in [("county", sim_c, ["FIPS", "CropCode", "WYEAR"]),
                             ("state", sim_s, STATE_KEYS)]:
        obs = nass.load(level, years, nass_dir, allow_fetch=allow_fetch, crops=CROPS)
        m = sim.merge(obs[keys + ["obs_kg_ha_dry"]], on=keys, how="inner")
        idc = COUNTY_KEYS if level == "county" else STATE_KEYS
        m = m[idc + CMP_TAIL]
        m.to_csv(out / f"{level}_comparison.csv", index=False)
        m.to_parquet(out / f"{level}_comparison.parquet")
        cmps[level] = m
        tables.append(metrics.metrics_table(m, level, crops=CROPS))
    met = pd.concat(tables, ignore_index=True)
    met.to_csv(out / "metrics_summary.csv", index=False)
    qc["pairs"] = {k: int(len(v)) for k, v in cmps.items()}
    (out / "qc.json").write_text(json.dumps(qc, indent=2, default=str))
    print(f"[4] pairs: county {len(cmps['county']):,}, state {len(cmps['state']):,}")
    for crop in CROPS:
        d = cmps["county"][cmps["county"].CropCode == crop]
        if d.empty:
            continue
        r = met[(met.level == "county") & (met.CropCode == crop) & (met.WYEAR == "ALL")].iloc[0]
        print(f"    {crop} county pooled: area-wtd bias "
              f"{metrics.area_weighted_bias_pct(d):+.0f}% | unweighted "
              f"{r.bias_ME / r.obs_mean * 100:+.0f}%  RRMSE {r.RRMSE_pct:.0f}%  "
              f"R2 {r.R2:.2f}  slope {r.slope:.2f}")

    # 6. figures
    if make_figures and len(cmps["county"]):
        fig = out / "figs"; fig.mkdir(exist_ok=True)
        c = cmps["county"]
        names = {"MZ": "Corn", "SB": "Soybean"}
        figures.scatter(c, fig / "scatter_county.png", "NASS observed", names=names)
        figures.timeseries(c, fig / "timeseries_national.png", "NASS observed", names=names)
        conus = cty[~cty.STATEFP.isin(NON_CONUS)].to_crs("EPSG:5070")
        figures.bias_map(c, conus, "FIPS", fig / "bias_map_county.png", names=names)
        print(f"[5] figures -> {fig}")

    if make_report:
        import report
        p = report.build(out, run_label=qc["source"])
        print(f"[6] report -> {p}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Tokki US run vs NASS")
    ap.add_argument("src", help="run folder, its result/ folder, or a result CSV")
    ap.add_argument("--out")
    ap.add_argument("--nass-dir", default=nass.DEFAULT_CACHE)
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--no-figures", action="store_true")
    ap.add_argument("--no-report", action="store_true")
    a = ap.parse_args(argv)
    run(a.src, a.out, a.nass_dir, not a.no_fetch, not a.no_figures, not a.no_report)


if __name__ == "__main__":
    main()
