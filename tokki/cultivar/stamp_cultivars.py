"""Stamp an explicit `cultivar` {code,name} onto every zone crop in a
unit-information JSONL (tokki.cultivar.cultivar_select): maize by growing-season GDD
(from the lookup table), soybean by latitude. Idempotent — re-running overwrites
cleanly.

Usage:
  python -m tokki.cultivar.stamp_cultivars data/usa/inputs/unit-information.jsonl
  python -m tokki.cultivar.stamp_cultivars <file.jsonl> --iso3 usa --gdd data/usa/inputs/cell-gdd.csv
"""

import argparse
import csv
import json
import os
import sys

from tokki import paths
from tokki.cultivar.cultivar_select import select_cultivar


def load_gdd(path):
    """cell5m -> climatological growing-season GDD; empty dict if unavailable."""
    if not path or not os.path.exists(path):
        return {}
    gdd = {}
    with open(path, newline="") as f:
        for row in csv.DictReader(f):
            try:
                gdd[int(row["cell5m"])] = float(row["gdd"])
            except (ValueError, KeyError):
                continue
    return gdd


def stamp(path, cul_dir, gdd_path):
    gdd_by_cell = load_gdd(gdd_path)
    records = []
    n_stamped = 0
    n_gdd = 0
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            lat = rec["y"]
            gdd = gdd_by_cell.get(rec.get("cell5m"))
            for crop in rec.get("crops", []):
                cv = select_cultivar(crop["code"], lat, cul_dir, gdd=gdd)
                if cv is not None:
                    crop["cultivar"] = cv
                    n_stamped += 1
                    if crop["code"] == "MZ" and gdd is not None:
                        n_gdd += 1
            records.append(rec)
    if n_gdd:
        print(f"> maize assigned by GDD for {n_gdd} crop-cell(s); "
              f"{'others' if n_gdd < n_stamped else 'none'} by latitude fallback")

    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        for rec in records:
            f.write(json.dumps(rec, ensure_ascii=False))
            f.write("\n")
    os.replace(tmp, path)
    return len(records), n_stamped


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("jsonl", help="unit-information JSONL to stamp in place")
    ap.add_argument("--iso3", default="usa",
                    help="country whose CUL calibration and GDD table to use (default usa)")
    ap.add_argument("--cul-dir", action="append",
                    help="CUL directory (repeatable, searched in order); default: the "
                         "country's calibration overlay, then the US calibration, then stock DSSAT")
    ap.add_argument("--gdd", help="cell5m,gdd lookup for maize assignment (default "
                    "data/<iso3>/inputs/cell-gdd.csv; maize falls back to latitude if a cell is missing)")
    args = ap.parse_args()
    cul_dirs = args.cul_dir or [str(d) for d in paths.cul_dir(args.iso3)]
    gdd = args.gdd or str(paths.inputs(args.iso3) / "cell-gdd.csv")
    cells, stamped = stamp(args.jsonl, cul_dirs, gdd)
    print(f"> stamped {stamped} crop-cultivar(s) across {cells} cell(s) in {args.jsonl}")


if __name__ == "__main__":
    main()
