#!/usr/bin/env python3
"""Draw a stratified random calibration subset of a unit-information table.

    python -m tokki.units.calib_subset arg unit-information-argentina \\
        --admin arg/raw/geo/departamento.shp:in1:2 --frac 0.15 [--seed 1]

Writes DATA/<iso3>/inputs/<table>-calib.jsonl. Cells are assigned to admin1 units by cell
centre (shapefile:id-column:number-of-leading-id-characters-that-form-admin1); within each
admin1 a simple random fraction ``--frac`` of cells is kept (at least ``--min`` per admin1).
Simple random sampling within strata keeps area-weighted means unbiased, so calibration
targets computed on the subset estimate those of the full table. Cells outside every polygon
form their own stratum. Records are copied unchanged.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd

from tokki import paths


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("iso3")
    ap.add_argument("table")
    ap.add_argument("--admin", required=True, help="shp:id_col:admin1_chars (shp under the data root)")
    ap.add_argument("--frac", type=float, default=0.15)
    ap.add_argument("--min", type=int, default=3)
    ap.add_argument("--seed", type=int, default=1)
    a = ap.parse_args(argv)

    inp = paths.inputs(a.iso3)
    recs = [json.loads(line) for line in open(inp / f"{a.table}.jsonl")]
    shp, idc, n1 = a.admin.split(":")
    adm = gpd.read_file(paths.DATA / shp).to_crs("EPSG:4326")
    adm["a1"] = adm[idc].astype(str).str[: int(n1)]
    pts = gpd.GeoDataFrame({"i": range(len(recs))},
                           geometry=gpd.points_from_xy([r["x"] for r in recs], [r["y"] for r in recs]),
                           crs="EPSG:4326")
    j = gpd.sjoin(pts, adm[["a1", "geometry"]], how="left", predicate="within").drop_duplicates("i")
    j["a1"] = j["a1"].fillna("none")
    rng = np.random.default_rng(a.seed)
    keep = []
    for _, g in j.groupby("a1"):
        k = min(len(g), max(a.min, int(round(a.frac * len(g)))))
        keep += list(rng.choice(g.i.values, k, replace=False))
    keep = sorted(keep)
    out = inp / f"{a.table}-calib.jsonl"
    with open(out, "w") as fh:
        for n, i in enumerate(keep):
            r = dict(recs[i], unitId=n)
            fh.write(json.dumps(r) + "\n")
    area = lambda rs: sum(c["area"] for r in rs for c in r["crops"])  # noqa: E731
    sub = [recs[i] for i in keep]
    print(f"{out.name}: {len(keep):,}/{len(recs):,} cells ({len(keep) / len(recs):.1%}), "
          f"{j.a1.nunique()} strata, crop area share {area(sub) / area(recs):.1%}")
    pd.Series([int(r["cell5m"]) for r in sub]).to_csv(out.with_suffix(".cells.txt"), index=False, header=False)


if __name__ == "__main__":
    main()
