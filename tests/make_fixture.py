#!/usr/bin/env python3
"""Cut a small, self-contained smoke fixture out of a country's full inputs.

    python tests/make_fixture.py --iso3 ukr --table unit-information-ukraine \\
        --cells 1972381,2321506,2586021 --weather 1995-2025_ukr-wh \\
        --years 2015-2018 --out tests/fixtures/ukr --name smoke

Writes <out>/unit-information-<name>.jsonl (unitIds renumbered from 0),
<out>/<CC>.SOL holding only those cells' profiles (with a *SOILS header), and
<out>/weather/{cell5m}.WTH trimmed to --years. The header lines (TAV/AMP) are
kept from the full file. Weather must cover one year past the last sowing year
for seasons that cross 1 January.
"""
import argparse
import json
from pathlib import Path

from tokki import paths
from tokki.soil.extract_sol import read_profiles


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso3", required=True)
    ap.add_argument("--table", required=True, help="table name in data/<iso3>/inputs (no .jsonl)")
    ap.add_argument("--cells", required=True, help="comma-separated cell5m ids")
    ap.add_argument("--weather", required=True, help="weather set name")
    ap.add_argument("--years", required=True, help="first-last, e.g. 2015-2018")
    ap.add_argument("--out", required=True)
    ap.add_argument("--name", default="smoke")
    a = ap.parse_args()

    cells = [int(c) for c in a.cells.split(",")]
    inp = paths.inputs(a.iso3)
    recs = {}
    with open(inp / f"{a.table}.jsonl") as fh:
        for line in fh:
            r = json.loads(line)
            if r["cell5m"] in cells:
                recs[r["cell5m"]] = r
    lost = [c for c in cells if c not in recs]
    if lost:
        raise SystemExit(f"cells not in {a.table}: {lost}")
    out = Path(a.out)
    (out / "weather").mkdir(parents=True, exist_ok=True)
    with open(out / f"unit-information-{a.name}.jsonl", "w") as fh:
        for i, c in enumerate(cells):
            fh.write(json.dumps({**recs[c], "unitId": i}) + "\n")

    prefixes = {recs[c]["soilProfileId"][:2] for c in cells}
    if len(prefixes) != 1:
        raise SystemExit(f"mixed soil prefixes {prefixes}")
    cc = prefixes.pop()
    ids = {recs[c]["soilProfileId"] for c in cells}
    _, prof, _ = read_profiles(inp / f"{cc}.SOL", ids)
    sol = out / f"{cc}.SOL"
    existing = {}
    if sol.is_file():          # several smoke tests may share one fixture folder
        _, existing, _ = read_profiles(sol)
    existing.update(prof)
    with open(sol, "w", encoding="latin-1") as fh:
        fh.write(f"*SOILS: Tokki smoke fixture ({a.iso3})\n\n")
        for k in sorted(existing):
            fh.write(existing[k].rstrip("\n") + "\n\n")

    y0, y1 = (int(v) for v in a.years.split("-"))
    for c in cells:
        lines = (paths.weather(a.iso3, a.weather) / f"{c}.WTH").read_text().splitlines(True)
        keep = [ln for ln in lines if not (ln[:7].isdigit() and not y0 <= int(ln[:4]) <= y1)]
        (out / "weather" / f"{c}.WTH").write_text("".join(keep))
    print(f"fixture {out}: {len(cells)} cells, {cc}.SOL, weather {y0}-{y1}")


if __name__ == "__main__":
    main()
