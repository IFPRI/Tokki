#!/usr/bin/env python3
"""Build data/<iso3>/inputs/cell-region.csv — the cell5m -> (country, ADM1) lookup.

Run once per country, whenever the set of modelled grid cells changes. The output
is a small CSV so that `tokki.units.subset_region` (and anyone reading the
data) can resolve a cell to a state without a GIS stack or the boundary files.

    # USA: 5-arcmin cells -> state postal code, via the Census county cartographic
    # boundary file (it carries STUSPS, so no separate state layer is needed)
    python -m tokki.units.assign_region --country US   # boundaries default to data/usa/raw/geo/

    # Brazil: cells -> UF code, via the IBGE state boundaries
    python -m tokki.units.assign_region --country BR \
        --input data/bra/inputs/unit-information-brazil-core.jsonl

Requires geopandas. It is deliberately NOT a dependency of the rest of the prep
pipeline: this script runs rarely and its output is kept in data/<iso3>/inputs/.
"""
import argparse
import csv
import json
import os
import sys

from tokki import paths

# Boundary layers are large and live outside the repo; the field carrying the
# ADM1 code differs per source, hence --adm1-field.
DEFAULTS = {
    "US": {"iso3": "usa", "boundaries": paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp",
           "adm1_field": "STUSPS"},
    "BR": {"iso3": "bra", "boundaries": paths.raw("bra") / "geo" / "BR_UF_2022.shp",
           "adm1_field": "SIGLA_UF"},
}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--country", required=True, choices=sorted(DEFAULTS))
    ap.add_argument("--input", help="JSONL whose cells are to be located "
                    "(default data/<iso3>/inputs/unit-information.jsonl)")
    ap.add_argument("--boundaries", help="polygon layer carrying the ADM1 code")
    ap.add_argument("--adm1-field", help="attribute holding the ADM1 code")
    ap.add_argument("--out", help="default data/<iso3>/inputs/cell-region.csv")
    ap.add_argument("--tolerance-deg", type=float, default=0.15,
                    help="max snap distance for cells whose centre falls outside every "
                         "polygon (coastal cells); 0 disables snapping")
    args = ap.parse_args()

    d = DEFAULTS[args.country]
    args.input = args.input or str(paths.inputs(d["iso3"]) / "unit-information.jsonl")
    args.out = args.out or str(paths.inputs(d["iso3"]) / "cell-region.csv")
    boundaries = args.boundaries or d["boundaries"]
    adm1_field = args.adm1_field or d["adm1_field"]
    if not boundaries:
        sys.exit(f"--boundaries is required for {args.country}")

    try:
        import warnings
        import geopandas as gpd
        # The nearest-polygon snap below measures distance in degrees on purpose:
        # --tolerance-deg is a small coastal nudge, not a metric distance, so the
        # geographic-CRS warning geopandas raises for sjoin_nearest is expected.
        warnings.filterwarnings("ignore", message="Geometry is in a geographic CRS")
    except ImportError:
        sys.exit("geopandas is required: pip install -e '.[geo]'")

    cells = {}
    with open(args.input) as f:
        for line in f:
            line = line.strip()
            if line:
                r = json.loads(line)
                cells[r["cell5m"]] = (r["x"], r["y"])
    print(f"{len(cells)} cells from {args.input}")

    pts = gpd.GeoDataFrame(
        {"cell5m": list(cells)},
        geometry=gpd.points_from_xy([v[0] for v in cells.values()],
                                    [v[1] for v in cells.values()]),
        crs="EPSG:4326",
    )

    poly = gpd.read_file(boundaries)[[adm1_field, "geometry"]].to_crs("EPSG:4326")
    poly = poly.rename(columns={adm1_field: "adm1"})

    joined = gpd.sjoin(pts, poly, how="left", predicate="within")
    # A point on a shared boundary matches both polygons; keep one.
    joined = joined.drop_duplicates("cell5m")

    missing = joined["adm1"].isna()
    print(f"matched within a polygon: {int((~missing).sum())}, unmatched: {int(missing.sum())}")

    # Coastal cells: a 5-arcmin centre can fall just offshore of a boundary drawn at
    # the coastline. Snap those to the nearest polygon rather than dropping them.
    if args.tolerance_deg > 0 and missing.any():
        near = gpd.sjoin_nearest(
            pts[missing.values][["cell5m", "geometry"]], poly,
            how="left", max_distance=args.tolerance_deg, distance_col="dist",
        ).drop_duplicates("cell5m")
        snapped = dict(zip(near["cell5m"], near["adm1"]))
        n = sum(1 for v in snapped.values() if isinstance(v, str))
        print(f"snapped to nearest polygon within {args.tolerance_deg} deg: {n}")
        joined = joined.set_index("cell5m")
        for c5, a1 in snapped.items():
            if isinstance(a1, str):
                joined.loc[c5, "adm1"] = a1
        joined = joined.reset_index()

    out = joined[["cell5m", "adm1"]].dropna(subset=["adm1"]).sort_values("cell5m")

    # Merge with any rows already present for other countries, so one file can hold
    # every modelled region.
    rows = {}
    if os.path.exists(args.out):
        with open(args.out, newline="") as f:
            for r in csv.DictReader(f):
                if r["country"] != args.country:
                    rows[int(r["cell5m"])] = (r["country"], r["adm1"])
    for c5, a1 in zip(out["cell5m"], out["adm1"]):
        rows[int(c5)] = (args.country, a1)

    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell5m", "country", "adm1"])
        for c5 in sorted(rows):
            w.writerow([c5, rows[c5][0], rows[c5][1]])
    print(f"wrote {args.out} ({len(rows)} rows)")

    unresolved = len(cells) - len(out)
    if unresolved:
        print(f"NOTE: {unresolved} cells could not be located and are absent from the "
              f"lookup; they will be excluded from every region subset.")


if __name__ == "__main__":
    main()
