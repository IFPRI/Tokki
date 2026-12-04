"""Compare a Tokki combined output CSV with an expected one.

    python3 tests/compare_outputs.py <actual.csv> <expected.csv>
    python3 tests/compare_outputs.py --canon <in.csv> <out.csv>   # write expected file

Rows are matched on (SoilProfileID, CropSlot, WaterSupply, CultivarCode, PDAT); WaterSupply
is empty for outputs written before the column existed. Every column is
compared except run bookkeeping (RUNNO, TRNO, EXNAME, TNAM). Exit 1 on any difference.
"""
import csv
import sys

IGNORE = {"RUNNO", "TRNO", "EXNAME", "TNAM"}


def load(path):
    with open(path, newline="") as f:
        rows = list(csv.DictReader(f))
    out = {}
    for r in rows:
        slot = r.get("CropSlot") or r.get("CropCode", "")
        key = (r["SoilProfileID"], slot, r.get("WaterSupply", ""), r["CultivarCode"], r["PDAT"])
        if key in out:
            raise SystemExit(f"duplicate row key {key} in {path}")
        out[key] = {k: v.strip() for k, v in r.items() if k not in IGNORE and k is not None}
    return out


def main(argv):
    if argv[0] == "--canon":
        rows = load(argv[1])
        cols = list(next(iter(rows.values())).keys())
        with open(argv[2], "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            for k in sorted(rows):
                w.writerow(rows[k])
        return 0
    actual, expected = load(argv[0]), load(argv[1])
    problems = []
    for k in sorted(set(actual) | set(expected)):
        if k not in actual:
            problems.append(f"missing row {k}")
        elif k not in expected:
            problems.append(f"unexpected row {k}")
        else:
            for col, ev in expected[k].items():
                av = actual[k].get(col)
                if av != ev:
                    problems.append(f"{k} {col}: expected {ev!r}, got {av!r}")
    for p in problems[:20]:
        print("   ", p)
    if len(problems) > 20:
        print(f"    ... {len(problems) - 20} more")
    print(f"  {len(actual)} rows, {len(problems)} differences")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
