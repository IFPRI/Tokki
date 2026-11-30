#!/usr/bin/env python3
"""Extract per-cell maize/soybean area and water regime for one country from MapSPAM.

    python -m tokki.spam.spam_cells --iso3 BRA \
        --harvested data/global/mapspam2020_v2r2/<harvested-area dir> \
        --out data/bra/inputs/spam-cells-bra.csv

Reproduces, for a new country, the two MapSPAM stages the US table was built from
(see countries/usa/constructing_unit-information.md, stages 1 and 6):

  * inclusion  — keep a cell if maize or soybean harvested area (all technologies,
                 the _TA file) is at least --min-area-ha, default 25 ha as for the US;
  * water      — per crop, "I" when irrigated / (irrigated + rainfed) > 0.5 from the
                 _TI and _TR files, else "R".

MapSPAM's own `name_adm1` is used for the state, so no boundary layer is needed.

Column naming differs between SPAM releases (2010 V2r0 writes `maiz_a`/`soyb_a`;
later releases prefix or suffix differently), so columns are matched by pattern
rather than by an exact name, and the resolved names are printed.
"""
import argparse
import csv
import glob
import os
import re
import sys

csv.field_size_limit(10_000_000)

CROPS = {"MZ": "maiz", "SB": "soyb"}

# Column names moved between SPAM releases, so every field is resolved by trying a
# list of candidates rather than hard-coding one release's schema:
#   2010 V2r0 : cell5m    iso3   name_adm1   maiz_a / maiz_i / maiz_r
#   2020 V2r2 : grid_code FIPS0  ADM1_NAME   maiz   (bare, in all three T* files)
# grid_code and cell5m are the same identifier - both are the flat 5-arcmin index
# row*4320 + col, verified against the x/y centroid the file also carries.
ID_COLS = ("cell5m", "grid_code")
ADM1_COLS = ("name_adm1", "ADM1_NAME")
COUNTRY_COLS = ("iso3", "FIPS0", "ADM0_NAME", "name_cntr")

# A country is named differently in each of those columns, so match against a set.
COUNTRY_ALIASES = {
    "BRA": {"BRA", "BR", "BRAZIL"},
    "USA": {"USA", "US", "UNITED STATES", "UNITED STATES OF AMERICA"},
}


def pick(fieldnames, candidates, label):
    for c in candidates:
        if c in fieldnames:
            return c
    sys.exit(f"no {label} column found; tried {candidates}, header has {fieldnames[:12]}")


def find_file(directory, tech):
    """Locate the {A,H}_{tech} CSV in a SPAM release directory."""
    hits = [p for p in glob.glob(os.path.join(directory, "*.csv"))
            if re.search(rf"_[AH]_{tech}\.csv$", os.path.basename(p), re.I)]
    if len(hits) != 1:
        sys.exit(f"expected exactly one *_{tech}.csv in {directory}, found {len(hits)}: "
                 f"{[os.path.basename(h) for h in hits]}")
    return hits[0]


def resolve_columns(header):
    """Map crop code -> column name, matching the SPAM stem case-insensitively."""
    out = {}
    for code, stem in CROPS.items():
        cands = [c for c in header if re.fullmatch(rf"{stem}(_[a-z]+)*", c, re.I)]
        if not cands:
            sys.exit(f"no column for {stem!r} in header sample: {header[:15]}")
        # Prefer the shortest match: `maiz_a` over `maiz_a_something`.
        out[code] = min(cands, key=len)
    return out


def country_values(iso3):
    return COUNTRY_ALIASES.get(iso3.upper(), {iso3.upper()})


def read_country(path, iso3, cols_wanted=True):
    """Stream one SPAM CSV, yielding rows for `iso3` only.

    SPAM ships these as latin-1, not UTF-8 — the adm1/adm2 name columns carry
    accented characters (Parana, Goias) that are invalid UTF-8 byte sequences.
    latin-1 decodes any byte, so read as latin-1 and drop a UTF-8 BOM by hand if
    a future release turns out to have one.
    """
    with open(path, newline="", encoding="latin-1") as f:
        reader = csv.DictReader(f)
        reader.fieldnames[0] = reader.fieldnames[0].lstrip("\ufeff")
        fn = reader.fieldnames
        cols = resolve_columns(fn)
        id_col = pick(fn, ID_COLS, "cell id")
        adm1_col = pick(fn, ADM1_COLS, "ADM1")
        ctry_cols = [c for c in COUNTRY_COLS if c in fn]
        if not ctry_cols:
            sys.exit(f"no country column; tried {COUNTRY_COLS}, header has {fn[:12]}")
        want = country_values(iso3)
        if cols_wanted:
            print(f"  {os.path.basename(path)}: crops {cols}, id {id_col!r}, "
                  f"adm1 {adm1_col!r}, country {ctry_cols}")
        n = 0
        for r in reader:
            if any((r.get(c) or "").strip().upper() in want for c in ctry_cols):
                # Normalise the release-specific names so callers see one schema.
                r["cell5m"] = r[id_col]
                r["adm1"] = (r.get(adm1_col) or "").strip()
                n += 1
                yield r, cols
        if n == 0:
            sys.exit(f"no rows matched {iso3} (tried {want} against {ctry_cols}) "
                     f"in {os.path.basename(path)}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso3", required=True, help="SPAM iso3 code, e.g. BRA")
    ap.add_argument("--harvested", required=True,
                    help="directory holding the harvested-area CSVs (_TA/_TI/_TR)")
    ap.add_argument("--min-area-ha", type=float, default=25.0)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    print(f"reading {args.iso3} from {args.harvested}")

    cells = {}
    for r, cols in read_country(find_file(args.harvested, "TA"), args.iso3):
        areas = {c: float(r[cols[c]] or 0) for c in CROPS}
        if max(areas.values()) < args.min_area_ha:
            continue
        cells[int(r["cell5m"])] = {
            "x": float(r["x"]), "y": float(r["y"]),
            "adm1": r["adm1"],
            "area": areas,
            "irr": {c: 0.0 for c in CROPS},
            "rain": {c: 0.0 for c in CROPS},
        }
    print(f"cells with >= {args.min_area_ha} ha of maize or soybean: {len(cells)}")

    for tech, key in (("TI", "irr"), ("TR", "rain")):
        for r, cols in read_country(find_file(args.harvested, tech), args.iso3):
            c5 = int(r["cell5m"])
            if c5 in cells:
                for c in CROPS:
                    cells[c5][key][c] = float(r[cols[c]] or 0)

    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    per_adm1 = {}
    with open(args.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell5m", "x", "y", "adm1",
                    "mz_area_ha", "mz_water", "sb_area_ha", "sb_water"])
        for c5 in sorted(cells):
            d = cells[c5]
            row = [c5, round(d["x"], 4), round(d["y"], 4), d["adm1"]]
            for c in ("MZ", "SB"):
                ti, tr = d["irr"][c], d["rain"][c]
                # Same rule as the US table: majority-irrigated cells are "I",
                # everything else (including all-zero cells) is "R".
                row += [round(d["area"][c], 2),
                        "I" if (ti + tr) > 0 and ti / (ti + tr) > 0.5 else "R"]
            w.writerow(row)
            a = per_adm1.setdefault(d["adm1"], [0, 0.0, 0.0])
            a[0] += 1
            a[1] += d["area"]["MZ"]
            a[2] += d["area"]["SB"]

    print(f"wrote {args.out}")
    print(f"{'ADM1':<22}{'cells':>7}{'maize Mha':>12}{'soy Mha':>10}")
    for adm1 in sorted(per_adm1, key=lambda k: -(per_adm1[k][1] + per_adm1[k][2])):
        n, mz, sb = per_adm1[adm1]
        print(f"{adm1:<22}{n:>7}{mz/1e6:>12.3f}{sb/1e6:>10.3f}")
    tot = [sum(v[i] for v in per_adm1.values()) for i in range(3)]
    print(f"{'TOTAL':<22}{tot[0]:>7}{tot[1]/1e6:>12.3f}{tot[2]/1e6:>10.3f}")


if __name__ == "__main__":
    main()
