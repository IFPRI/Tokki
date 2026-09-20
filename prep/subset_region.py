#!/usr/bin/env python3
"""Cut a named region out of a unit-information file.

    python3 prep/subset_region.py cornbelt

writes `res/input/unit-information-cornbelt.jsonl` holding only the cells whose
state is listed for that region in `prep/regions.py`. Point `config.yml` at it
with `tableNameUnitInformation: unit-information-cornbelt`.

Subsetting is cell-wise and lossless — records are copied through unchanged, so
the result is still schema-valid and still resolves against the same soil file
and the same per-cell weather directory (weather is one file per cell5m, so a
smaller region simply reads fewer of them; nothing needs regenerating).

Standard library only, by design: this runs as part of the normal prep pipeline,
unlike `prep/assign_region.py` which needs geopandas and runs rarely.
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regions as regions_mod  # noqa: E402

INPUT_DIR = "res/input"
LOOKUP = os.path.join(INPUT_DIR, "cell-region.csv")


def load_lookup(path):
    if not os.path.exists(path):
        sys.exit(f"{path} not found — build it first with prep/assign_region.py")
    lut = {}
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            lut[int(r["cell5m"])] = (r["country"], r["adm1"])
    return lut


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("region", help=f"one of: {', '.join(sorted(regions_mod.REGIONS))}")
    ap.add_argument("--input", default=os.path.join(INPUT_DIR, "unit-information.jsonl"))
    ap.add_argument("--out", help="default: res/input/unit-information-<region>.jsonl")
    ap.add_argument("--lookup", default=LOOKUP)
    args = ap.parse_args()

    spec = regions_mod.get(args.region)
    wanted = set(spec["adm1"])
    country = spec["country"]
    out_path = args.out or os.path.join(INPUT_DIR, f"unit-information-{args.region}.jsonl")

    lut = load_lookup(args.lookup)

    kept = skipped_region = unlocated = 0
    area = {}
    per_adm1 = {}
    with open(args.input) as fin, open(out_path, "w") as fout:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            loc = lut.get(rec["cell5m"])
            if loc is None:
                unlocated += 1
                continue
            if loc[0] != country or loc[1] not in wanted:
                skipped_region += 1
                continue
            fout.write(json.dumps(rec) + "\n")
            kept += 1
            per_adm1[loc[1]] = per_adm1.get(loc[1], 0) + 1
            for c in rec["crops"]:
                area[c["code"]] = area.get(c["code"], 0.0) + c["area"]

    print(f"region {args.region}: {spec['description']}")
    print(f"  states   : {' '.join(sorted(wanted))}")
    print(f"  kept     : {kept} cells   (out of region: {skipped_region}, unlocated: {unlocated})")
    for a1 in sorted(per_adm1, key=lambda k: -per_adm1[k]):
        print(f"      {a1}: {per_adm1[a1]} cells")
    for code in sorted(area):
        print(f"  {code:>4} area: {area[code]/1e6:.2f} Mha")
    print(f"  wrote    : {out_path}")

    if kept == 0:
        sys.exit("no cells matched — check that cell-region.csv covers this country")


if __name__ == "__main__":
    main()
