#!/usr/bin/env python3
"""US observed county yields from USDA NASS QuickStats: winter wheat, corn (grain), soybean.

    python countries/usa/analysis/obs_nass.py --crop WH|MZ|SB [--years 1995-2025]

Needs NASS_API_KEY (environment or REPO/.env; never commit it). Pulls SURVEY county yield
(bu/acre) and harvested area (acres), all production practices. Raw JSON rows are cached per
year in DATA/usa/raw/obs/nass-<crop>/; the tidy table is written to
DATA/usa/raw/obs/obs_usa_<crop>_county.parquet in the shared observed-yield schema
(see tokki.analysis.obs_compare). NASS years are harvest years. Slot = crop code.
County "other (combined)" rows are dropped. admin_id = 5-digit FIPS (GEOID of the Census
county shapefile), admin1_id = 2-digit state FIPS.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
from pathlib import Path

import pandas as pd

from tokki import paths

_spec = importlib.util.spec_from_file_location("nass", Path(__file__).with_name("nass.py"))
nass = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nass)

CROPS = {  # code: (commodity, yield short_desc, area short_desc, kg per bushel, market moisture)
    "WH": ("WHEAT", "WHEAT, WINTER - YIELD, MEASURED IN BU / ACRE", "WHEAT, WINTER - ACRES HARVESTED",
           27.2155, 0.135),
    "MZ": ("CORN", "CORN, GRAIN - YIELD, MEASURED IN BU / ACRE", "CORN, GRAIN - ACRES HARVESTED",
           25.4012, 0.155),
    "SB": ("SOYBEANS", "SOYBEANS - YIELD, MEASURED IN BU / ACRE", "SOYBEANS - ACRES HARVESTED",
           27.2155, 0.130),
}


def fetch_year(crop: str, y: int, key: str, cache: Path) -> list[dict]:
    f = cache / f"{crop.lower()}_county_{y}.json"
    if f.exists():
        return json.loads(f.read_text())
    rows = []
    com, ys, ar = CROPS[crop][:3]
    for var, short in {"yield": ys, "area": ar}.items():
        q = {"key": key, "source_desc": "SURVEY", "sector_desc": "CROPS", "commodity_desc": com,
             "short_desc": short, "agg_level_desc": "COUNTY", "domain_desc": "TOTAL",
             "reference_period_desc": "YEAR", "year": str(y), "format": "JSON"}
        for d in nass._get(q):
            ansi = d.get("county_ansi", "").strip()
            if not (len(ansi) == 3 and ansi.isdigit()):
                continue
            rows.append({"var": var, "fips": d["state_fips_code"].zfill(2) + ansi,
                         "name": d["county_name"].title() + ", " + d["state_alpha"],
                         "year": int(d["year"]), "value": d["Value"]})
    f.write_text(json.dumps(rows))
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--crop", required=True, choices=sorted(CROPS))
    ap.add_argument("--years", default="1995-2025")
    a = ap.parse_args(argv)
    key = nass.api_key()
    if not key:
        raise SystemExit("no NASS API key: set NASS_API_KEY or add it to REPO/.env")
    out_dir = paths.DATA / "usa" / "raw" / "obs"
    cache = out_dir / f"nass-{'wheat' if a.crop == 'WH' else a.crop.lower()}"
    KG_PER_BU, MOISTURE = CROPS[a.crop][3:]
    cache.mkdir(parents=True, exist_ok=True)
    y0, y1 = map(int, a.years.split("-"))
    rows = []
    for y in range(y0, y1 + 1):
        r = fetch_year(a.crop, y, key, cache)
        print(f"{y}: {len(r):,} rows")
        rows += r
    d = pd.DataFrame(rows)
    d["v"] = pd.to_numeric(d.value.str.replace(",", ""), errors="coerce")   # (D) etc. -> NaN
    d = d.pivot_table(index=["fips", "name", "year"], columns="var", values="v", aggfunc="first").reset_index()
    d = d.dropna(subset=["yield", "area"])
    d = d[(d["yield"] > 0) & (d.area > 0)]
    ha = d.area * nass.HA_PER_AC
    t = pd.DataFrame({"iso3": "USA", "admin1_id": d.fips.str[:2], "admin_id": d.fips, "admin_name": d.name,
                      "crop": a.crop, "slot": a.crop, "harvest_year": d.year, "area_harv_ha": ha,
                      "yield_rep_kg_ha": d["yield"] * KG_PER_BU / nass.HA_PER_AC, "moisture": MOISTURE})
    t["prod_t"] = t.yield_rep_kg_ha * ha / 1000
    t["obs_kg_ha_dry"] = t.yield_rep_kg_ha * (1 - MOISTURE)
    cols = ["iso3", "admin1_id", "admin_id", "admin_name", "crop", "slot", "harvest_year",
            "area_harv_ha", "prod_t", "yield_rep_kg_ha", "moisture", "obs_kg_ha_dry"]
    out = out_dir / f"obs_usa_{'wheat' if a.crop == 'WH' else a.crop.lower()}_county.parquet"
    t[cols].sort_values(["harvest_year", "admin_id"]).to_parquet(out, index=False)
    print(f"wrote {out}: {len(t):,} rows, {t.admin_id.nunique():,} counties")


if __name__ == "__main__":
    main()
