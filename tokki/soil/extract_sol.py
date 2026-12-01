#!/usr/bin/env python3
"""Cut a country .SOL for a set of grid cells out of the SoilGrids-for-DSSAT 10 km files.

    python -m tokki.soil.extract_sol --prefix UA \\
        --tables data/ukr/inputs/unit-information-ukraine-wh.jsonl \\
        --out data/ukr/inputs/UA.SOL

    # USA: keep the SSURGO-based profiles already in US.SOL, add 10 km profiles for
    # cells it lacks
    python -m tokki.soil.extract_sol --prefix US --base data/usa/inputs/US.SOL \\
        --tables data/usa/inputs/unit-information-usa-wh.jsonl --out data/usa/inputs/US.SOL

Source: the SoilGrids-for-DSSAT 10 km country libraries (Han, Ines & Koo, 2019,
Harvard Dataverse doi:10.7910/DVN/1PEEY0), one <CC>.SOL per country in
data/global/soilgrids-dssat/. Their profile ids are already `<CC><cell5m>` on the
same 5-arcmin grid Tokki uses (checked: each id's cell centre equals the profile's
LAT/LONG), so a cell's profile is taken as is.

A cell with no profile in the source (coast, water body, urban mask) gets a clone of
the nearest profile within --max-dist degrees. Only the 10-character id on the
`*` line is replaced (DSSAT reads .SOL by fixed columns); the SITE line keeps the
donor's coordinates, so the donor stays traceable. Clones are listed in
<out>.donors.csv. Cells with no profile within reach are listed and left out; the
table builder must drop them (or re-run with a larger --max-dist).

--base keeps every profile of an existing file (used for the USA, whose SSURGO-
based profiles are better than SoilGrids where they exist) and only adds cells that
file lacks.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

from tokki import paths
from tokki.weather.cells import centre

SOURCE_DIR = paths.GLOBAL / "soilgrids-dssat"


def read_profiles(path: Path, wanted: set[str] | None = None):
    """(header_lines, {id: text}, {id: (x, y)}) for a .SOL file.

    Every profile's id goes into the coordinate index; only ids in `wanted` (or
    all, when wanted is None) keep their text, so a 400 MB file stays cheap.
    """
    header, texts, xy = [], {}, {}
    cur, buf = None, []

    def flush():
        if cur is not None and (wanted is None or cur in wanted):
            texts[cur] = "".join(buf)

    with open(path, encoding="latin-1") as fh:
        for line in fh:
            if line.startswith("*") and not line.upper().startswith("*SOILS"):
                flush()
                cur, buf = line[1:11].strip(), [line]
                if cur[2:].isdigit():
                    xy[cur] = centre(int(cur[2:]))
                continue
            if cur is None:
                header.append(line)
            else:
                buf.append(line)
    flush()
    return header, texts, xy


def cells_from_tables(tables) -> dict[int, tuple[float, float]]:
    out = {}
    for t in tables:
        with open(t) as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    out[int(r["cell5m"])] = (float(r["x"]), float(r["y"]))
    return out


def cells_from_csv(path) -> dict[int, tuple[float, float]]:
    with open(path, newline="") as fh:
        return {int(r["cell5m"]): (float(r["x"]), float(r["y"])) for r in csv.DictReader(fh)}


def rename(text: str, new_id: str) -> str:
    """Replace the 10-character profile id in columns 2-11 of the * line only."""
    first, rest = text.split("\n", 1)
    return "*" + f"{new_id:<10}" + first[11:] + "\n" + rest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--prefix", required=True, help="2-letter soil id prefix, e.g. UA")
    ap.add_argument("--tables", nargs="*", default=[], help="unit-information .jsonl file(s)")
    ap.add_argument("--cells", help="or a csv with cell5m,x,y")
    ap.add_argument("--source", help="10 km .SOL (default data/global/soilgrids-dssat/<PREFIX>.SOL)")
    ap.add_argument("--base", help="existing .SOL whose profiles are kept as they are")
    ap.add_argument("--max-dist", type=float, default=0.25,
                    help="max distance (deg) to a donor profile (default 0.25, ~3 cells)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)

    pre = a.prefix.upper()
    cells = cells_from_tables(a.tables)
    if a.cells:
        cells.update(cells_from_csv(a.cells))
    if not cells:
        sys.exit("no cells: give --tables and/or --cells")
    ids = {c: f"{pre}{c:08d}" for c in cells}

    base_header, base = [], {}
    if a.base:
        base_header, base, _ = read_profiles(Path(a.base))
        print(f"base {a.base}: {len(base)} profiles kept")
    need = {c for c, i in ids.items() if i not in base}
    src = Path(a.source) if a.source else SOURCE_DIR / f"{pre}.SOL"
    header, texts, xy = read_profiles(src, {ids[c] for c in need})
    print(f"source {src}: {len(xy)} profiles; {len(need)} cells to fill")

    direct = {c for c in need if ids[c] in texts}
    missing = sorted(need - direct)
    donors, unfilled = {}, []
    if missing:
        pool = [k for k in xy if k.startswith(pre)]
        arr = np.array([xy[k] for k in pool])
        for c in missing:
            x, y = cells[c]
            d = np.hypot(arr[:, 0] - x, arr[:, 1] - y)
            j = int(d.argmin())
            if d[j] <= a.max_dist:
                donors[c] = (pool[j], round(float(d[j]), 4))
            else:
                unfilled.append(c)
        _, more, _ = read_profiles(src, {v[0] for v in donors.values()})
        for c, (donor, _) in donors.items():
            texts[ids[c]] = rename(more[donor], ids[c])

    out = Path(a.out)
    profiles = dict(base)
    for c in need:
        if ids[c] in texts:
            profiles[ids[c]] = texts[ids[c]]
    hdr = base_header or header or ["*SOILS: SoilGrids-for-DSSAT 10 km\n", "\n"]
    tmp = out.with_suffix(out.suffix + ".tmp")
    with open(tmp, "w", encoding="latin-1") as fh:
        fh.writelines(hdr)
        for k in sorted(profiles):
            t = profiles[k]
            fh.write(t if t.endswith("\n\n") else t.rstrip("\n") + "\n\n")
    tmp.replace(out)
    with open(str(out) + ".donors.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["cell5m", "soilProfileId", "donor_profile", "dist_deg"])
        for c in sorted(donors):
            w.writerow([c, ids[c], *donors[c]])
    print(f"wrote {out}: {len(profiles)} profiles ({len(direct)} direct, {len(donors)} cloned "
          f"from a neighbour, {len(base) and len(set(ids.values()) & set(base))} from base)")
    if unfilled:
        print(f"** {len(unfilled)} cell(s) have no profile within {a.max_dist} deg: "
              f"{unfilled[:10]}{' ...' if len(unfilled) > 10 else ''}")
        with open(str(out) + ".unfilled.csv", "w") as fh:
            fh.write("cell5m\n" + "".join(f"{c}\n" for c in unfilled))
    return 0


if __name__ == "__main__":
    sys.exit(main())
