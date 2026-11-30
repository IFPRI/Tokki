#!/usr/bin/env python3
"""Give newly-included US cells a soil profile, copied from their nearest neighbour.

    python countries/usa/prep/extend_us_sol.py --new data/usa/inputs/new-us-cells.csv

WHY A COPY AND NOT A FRESH BUILD
--------------------------------
`data/usa/inputs/US.SOL` was built from ISRIC SoilGrids v2 some time ago, and rebuilding
the same cells from SoilGrids today does not reproduce it: over a 300-cell sample
the textures correlate only about 0.6, with current SoilGrids running ~4 points
higher in clay and ~8 points lower in sand. (The pedotransfer is not the cause --
Saxton & Rawls reproduces US.SOL's own hydraulics from its own textures to within
its 3-decimal rounding. It is the soil inputs that have moved, whether through a
SoilGrids revision or a different sampling in the original build.)

So building the ~3,800 new cells from today's SoilGrids would drop them into the
library on a visibly different basis from the 43,000 neighbours they sit beside --
an artificial soil discontinuity in exactly the fringe and infill cells where new
cells appear. Copying the nearest existing profile keeps the whole US library
internally consistent, which matters more here than having the newest soil data
for 8% of cells.

It is an approximation, and its quality is the donor distance: 75% of new cells
have a donor within 20 km and 91% within 50 km, but a thin tail reaches ~200 km.
Only 0.03% of modelled crop area sits in cells with a donor beyond 50 km.

If the whole library is ever rebuilt from current SoilGrids, rebuild ALL of it
(tokki/soil/build_sol.py --prefix US) rather than patching, and re-validate the US yield
baseline afterwards -- the soil change is large enough to move it.
"""
import argparse
import csv
import os
import sys

from tokki import paths  # noqa: E402

INPUT_DIR = str(paths.inputs("usa"))


def read_blocks(path):
    """cell5m -> the profile's raw lines, header first."""
    blocks, cur, key = {}, [], None
    for line in open(path, errors="replace"):
        line = line.rstrip("\n")
        if line.startswith("*") and len(line) > 11 and line[1:3].isalpha() and line[3:11].isdigit():
            if key is not None:
                blocks[key] = cur
            key, cur = int(line[3:11]), [line]
        elif key is not None:
            cur.append(line)
    if key is not None:
        blocks[key] = cur
    return blocks


def relabel(lines, new_id, lat, lon):
    """Copy a profile under a new id and coordinates.

    Only the 10-character soil id and the LAT/LONG fields are touched, each
    rewritten at exactly its original width. DSSAT's soil reader is fixed-column:
    a substitution that changes a field's width shifts every later field and the
    profile fails to load with error 5010.
    """
    out = list(lines)
    out[0] = out[0][0] + new_id + out[0][11:]
    for i, ln in enumerate(out):
        if i and out[i - 1].startswith("@SITE"):
            out[i] = ln[:20] + f"{lat:>13.3f}{lon:>9.3f}" + ln[42:]
            break
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sol", default=os.path.join(INPUT_DIR, "US.SOL"))
    ap.add_argument("--new", default=os.path.join(INPUT_DIR, "new-us-cells.csv"))
    ap.add_argument("--out", help="default: in place")
    args = ap.parse_args()
    out_path = args.out or args.sol

    blocks = read_blocks(args.sol)
    print(f"{args.sol}: {len(blocks):,} existing profiles")

    added, skipped, missing = [], 0, 0
    for r in csv.DictReader(open(args.new, newline="")):
        c5 = int(r["cell5m"])
        if c5 in blocks:
            skipped += 1
            continue
        donor = r["donor_cell5m"]
        if not donor or int(donor) not in blocks:
            missing += 1
            continue
        added.append(relabel(blocks[int(donor)], f"US{c5:08d}",
                             float(r["y"]), float(r["x"])))

    with open(out_path, "a" if out_path == args.sol else "w") as f:
        if out_path != args.sol:
            for k in sorted(blocks):
                f.write("\n".join(blocks[k]).rstrip("\n") + "\n\n")
        for b in added:
            f.write("\n".join(b).rstrip("\n") + "\n\n")

    print(f"appended {len(added):,} copied profiles "
          f"({skipped:,} already present, {missing:,} with no donor)")
    print(f"{out_path}: {len(blocks) + len(added):,} profiles")


if __name__ == "__main__":
    main()
