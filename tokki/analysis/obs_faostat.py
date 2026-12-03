#!/usr/bin/env python3
"""National observed yields from the FAOSTAT bulk file, in the shared observed-yield schema.

    python -m tokki.analysis.obs_faostat --iso3 AUS,UKR --item Wheat --slot WH --moisture 0.125

Source (public, CC BY 4.0): FAOSTAT "Production: Crops and livestock products" bulk download
https://bulks-faostat.fao.org/production/Production_Crops_Livestock_E_All_Data.zip, saved in
DATA/world/raw/obs/faostat/. Writes DATA/world/raw/obs/obs_faostat_<slot>.parquet with
admin_id = admin1_id = ISO3 (match with Natural Earth admin-0 ADM0_A3, see the country
obs.yml). FAOSTAT years are the calendar year in which the harvest starts, which equals
Tokki's harvest year (sowing year, or +1 when sown after day 180). FAOSTAT does not report a
moisture basis; ``--moisture`` is the assumed standard (wheat ~12.5%), so level bias carries
that uncertainty (about +/-2%).
"""
from __future__ import annotations

import argparse
import zipfile

import pandas as pd

from tokki import paths

M49 = {"AUS": "'036", "UKR": "'804", "USA": "'840", "ARG": "'032", "BRA": "'076"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso3", required=True)
    ap.add_argument("--item", required=True, help="FAOSTAT item name, e.g. Wheat")
    ap.add_argument("--slot", required=True)
    ap.add_argument("--moisture", type=float, required=True)
    a = ap.parse_args(argv)
    d0 = paths.DATA / "world" / "raw" / "obs"
    z = zipfile.ZipFile(d0 / "faostat" / "Production_Crops_Livestock_E_All_Data.zip")
    d = pd.read_csv(z.open("Production_Crops_Livestock_E_All_Data_NOFLAG.csv"), encoding="latin-1",
                    low_memory=False)
    rows = []
    for iso in a.iso3.split(","):
        w = d[(d.Item == a.item) & (d["Area Code (M49)"] == M49[iso])].set_index("Element")
        ycols = [c for c in w.columns if c.startswith("Y") and c[1:].isdigit()]
        for c in ycols:
            area, prod = w.at["Area harvested", c], w.at["Production", c]
            if pd.notna(area) and pd.notna(prod) and area > 0:
                rows.append({"iso3": iso, "admin1_id": iso, "admin_id": iso, "admin_name": w.Area.iloc[0],
                             "crop": a.slot[:2], "slot": a.slot, "harvest_year": int(c[1:]),
                             "area_harv_ha": area, "prod_t": prod, "yield_rep_kg_ha": 1000 * prod / area,
                             "moisture": a.moisture})
    t = pd.DataFrame(rows)
    t["obs_kg_ha_dry"] = t.yield_rep_kg_ha * (1 - a.moisture)
    out = d0 / f"obs_faostat_{a.slot}.parquet"
    t.to_parquet(out, index=False)
    print(f"wrote {out}: {len(t)} rows")
    print(t.groupby("iso3").harvest_year.agg(["min", "max"]))


if __name__ == "__main__":
    main()
