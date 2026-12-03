#!/usr/bin/env python3
"""Brazilian observed maize and soybean yields from IBGE PAM (SIDRA API), per municipality.

    python countries/bra/analysis/obs_ibge.py [--years 1995-2024] [--refresh]

Tables (public, no key):
    1612  PAM temporary crops: soybean (c81=2713) and maize total (2711), 1974-
    839   maize by season: 1st crop (114253) and 2nd crop / safrinha (114254), 2003-
Variables: 216 harvested area (ha), 214 production (t), 112 reported yield (kg/ha).

Raw JSON is cached in DATA/bra/raw/obs/sidra/; the tidy table is written to
DATA/bra/raw/obs/obs_bra_muni.parquet in the shared observed-yield schema
(see tokki.analysis.obs). IBGE years are harvest years. Slots: SB, MZ (1st crop),
MZ2 (2nd crop) from table 839, plus MZ_ALL (total maize) from 1612 for years before 2003.
"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from pathlib import Path

import pandas as pd

from tokki import paths

API = "https://apisidra.ibge.gov.br/values/t/{t}/n6/all/v/216,214,112/p/{y}/c81/{c}"
JOBS = [  # table, products, first year, {product code: slot}
    (1612, "2711,2713", 1974, {"2713": "SB", "2711": "MZ_ALL"}),
    (839, "114253,114254", 2003, {"114253": "MZ", "114254": "MZ2"}),
]
VAR = {"216": "area_harv_ha", "214": "prod_t", "112": "yield_rep_kg_ha"}
MOISTURE = {"SB": 0.14, "MZ": 0.14, "MZ2": 0.14, "MZ_ALL": 0.14}   # Brazilian commercial standard


def fetch(t: int, y: int, prods: str, cache: Path, refresh: bool) -> list[dict]:
    f = cache / f"t{t}_{y}.json"
    if f.exists() and not refresh:
        return json.loads(f.read_text())
    for attempt in range(4):
        try:
            with urllib.request.urlopen(API.format(t=t, y=y, c=prods), timeout=300) as r:
                data = json.loads(r.read())
            f.write_text(json.dumps(data))
            return data
        except Exception as e:  # noqa: BLE001 - network retries
            print(f"  t{t} {y}: {e}; retry {attempt + 1}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"SIDRA fetch failed: table {t} year {y}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--years", default="1995-2024")
    ap.add_argument("--refresh", action="store_true")
    a = ap.parse_args(argv)
    y0, y1 = map(int, a.years.split("-"))
    out_dir = paths.DATA / "bra" / "raw" / "obs"
    cache = out_dir / "sidra"
    cache.mkdir(parents=True, exist_ok=True)

    rows = []
    for t, prods, first, slots in JOBS:
        for y in range(max(y0, first), y1 + 1):
            data = fetch(t, y, prods, cache, a.refresh)
            for r in data[1:]:
                if r["D4C"] not in slots or r["V"] in ("-", "...", "X", ".."):
                    continue
                rows.append((r["D1C"], r["D1N"], int(r["D3C"]), slots[r["D4C"]], VAR[r["D2C"]],
                             float(r["V"]) if r["V"] not in ("0",) else 0.0))
            print(f"t{t} {y}: {len(data) - 1:,} values")
    d = pd.DataFrame(rows, columns=["admin_id", "admin_name", "harvest_year", "slot", "var", "v"])
    d = d.pivot_table(index=["admin_id", "admin_name", "harvest_year", "slot"], columns="var",
                      values="v", aggfunc="first").reset_index()
    d.columns.name = None
    d["iso3"] = "BRA"
    d["admin1_id"] = d.admin_id.str[:2]
    d["crop"] = d.slot.str[:2]
    d = d[(d.area_harv_ha > 0) & (d.prod_t > 0)].copy()
    d["moisture"] = d.slot.map(MOISTURE)
    d["obs_kg_ha_dry"] = 1000 * d.prod_t / d.area_harv_ha * (1 - d.moisture)
    cols = ["iso3", "admin1_id", "admin_id", "admin_name", "crop", "slot", "harvest_year",
            "area_harv_ha", "prod_t", "yield_rep_kg_ha", "moisture", "obs_kg_ha_dry"]
    out = out_dir / "obs_bra_muni.parquet"
    d[cols].sort_values(["slot", "harvest_year", "admin_id"]).to_parquet(out, index=False)
    print(f"wrote {out}: {len(d):,} rows")
    print(d.groupby(["slot"]).harvest_year.agg(["min", "max", "count"]))


if __name__ == "__main__":
    main()
