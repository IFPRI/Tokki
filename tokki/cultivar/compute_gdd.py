#!/usr/bin/env python3
"""Growing-season GDD per grid cell, for the maize cultivar assignment.

    python -m tokki.cultivar.compute_gdd --validate          # reproduce existing US values
    python -m tokki.cultivar.compute_gdd --input <cells.jsonl> \
        --weather data/usa/weather/1995-2025_usa-mzsb --append data/usa/inputs/cell-gdd.csv

`data/usa/inputs/cell-gdd.csv` drives the maize maturity choice (tokki.cultivar.cultivar_select),
but the script that produced it was not kept. The definition below was recovered by
fitting candidate formulations against the stored values and reproduces them to a
mean absolute error of 0.2 degree-days with r = 1.0000 over a 53-cell sample, so
values appended here are on exactly the same basis as the existing ones. `--validate`
re-runs that check.

Definition, per the README and confirmed by the fit:
  * modified growing degree days, base 10 C: (min(TMAX,30) + max(TMIN,10))/2 - 10,
    floored at zero -- both caps matter, and omitting the 10 C floor on TMIN shifts
    the result by about -54 degree-days;
  * accumulated from the cell's maize planting date to the first fall frost,
    the first day from 1 August (DOY 213) with TMIN <= 0 C, or year end if none;
  * averaged over the years present in the weather file (1995-2025).
"""
import argparse
import csv
import json
import os
import sys

import numpy as np

from tokki import paths

WEATHER = str(paths.weather("usa", "1995-2025_usa-mzsb"))   # default; pass --weather for other sets
FROST_C = 0.0
FROST_FROM_DOY = 213


def read_wth(path):
    lines = [l for l in open(path).read().splitlines()[4:] if l.strip()]
    yr = np.array([int(l[:4]) for l in lines])
    doy = np.array([int(l[4:7]) for l in lines])
    tmax = np.array([float(l[13:19]) for l in lines])
    tmin = np.array([float(l[19:25]) for l in lines])
    return yr, doy, tmax, tmin


def season_gdd(path, planting_doy):
    yr, doy, tmax, tmin = read_wth(path)
    daily = np.maximum((np.minimum(tmax, 30.0) + np.maximum(tmin, 10.0)) / 2.0 - 10.0, 0.0)
    totals = []
    for y in np.unique(yr):
        m = yr == y
        d, n, g = doy[m], tmin[m], daily[m]
        start = int(np.searchsorted(d, planting_doy))
        fall = np.where((d >= FROST_FROM_DOY) & (n <= FROST_C))[0]
        end = int(fall[0]) if len(fall) else len(d)
        if end > start:
            totals.append(g[start:end].sum())
    return float(np.mean(totals)) if totals else float("nan")


def cells_from(path):
    out = []
    for line in open(path):
        line = line.strip()
        if line:
            r = json.loads(line)
            mz = next((c for c in r["crops"] if c["code"] in ("MZ", "MZ2")), None)
            if mz:
                out.append((r["cell5m"], mz["plantingDate"]))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--input", help="unit-information JSONL of cells to compute")
    ap.add_argument("--weather", default=WEATHER)
    ap.add_argument("--append", help="cell-gdd.csv to merge the results into")
    ap.add_argument("--validate", action="store_true")
    ap.add_argument("--n", type=int, default=60)
    args = ap.parse_args()

    if args.validate:
        have = {int(r["cell5m"]): float(r["gdd"])
                for r in csv.DictReader(open(paths.inputs("usa") / "cell-gdd.csv", newline=""))}
        import random
        random.seed(3)
        cells = [c for c in cells_from(paths.inputs("usa") / "unit-information.jsonl") if c[0] in have]
        got, exp = [], []
        for c5, pd in random.sample(cells, min(args.n, len(cells))):
            p = f"{args.weather}/{c5}.WTH"
            if not os.path.exists(p):
                continue
            v = season_gdd(p, pd)
            if np.isfinite(v):
                got.append(v)
                exp.append(have[c5])
        got, exp = np.array(got), np.array(exp)
        print(f"validate: n={len(got)}  bias {np.mean(got-exp):+.2f}  "
              f"mean|err| {np.mean(abs(got-exp)):.2f}  corr {np.corrcoef(got, exp)[0, 1]:.4f}")
        return

    if not args.input:
        sys.exit("--input is required (or use --validate)")
    rows, missing = {}, 0
    cells = cells_from(args.input)
    for i, (c5, pd) in enumerate(cells, 1):
        p = f"{args.weather}/{c5}.WTH"
        if not os.path.exists(p):
            missing += 1
            continue
        v = season_gdd(p, pd)
        if np.isfinite(v):
            rows[c5] = int(round(v))
        if i % 1000 == 0:
            print(f"  {i}/{len(cells)}", flush=True)
    print(f"computed {len(rows):,} of {len(cells):,} ({missing:,} without a weather file)")

    if args.append:
        existing = {}
        if os.path.exists(args.append):
            for r in csv.DictReader(open(args.append, newline="")):
                existing[int(r["cell5m"])] = r["gdd"]
        existing.update({k: str(v) for k, v in rows.items()})
        with open(args.append, "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["cell5m", "gdd"])
            for c5 in sorted(existing):
                w.writerow([c5, existing[c5]])
        print(f"wrote {args.append}: {len(existing):,} rows")


if __name__ == "__main__":
    main()
