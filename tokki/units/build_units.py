#!/usr/bin/env python3
"""Build a unit-information table from MapSPAM cells and a country agronomy module.

    python -m tokki.units.build_units argentina
    python -m tokki.units.build_units usa-wheat --exclude countries/usa/excluded-cells.csv

`<region>` is a name from countries/<iso3>/regions.yml. Its entry says which
agronomy module to use (`agronomy: prep/agronomy.py`, relative to the country
folder) and which ADM1 units to keep (`adm1:`, codes as the module defines them).
Writes data/<iso3>/inputs/unit-information-<region>.jsonl and merges the cells
into data/<iso3>/inputs/cell-region.csv.

The builder is country-agnostic. Everything that is a judgement about a country's
agriculture lives in its agronomy module, which provides:

    COUNTRY            ISO2 code: soil id prefix and the cell-region.csv country
    SPAM_CELLS         file name in data/<iso3>/inputs/ written by tokki.spam.spam_cells
    ADM1               {MapSPAM ADM1_NAME: code}
    slots(adm1)        crop-slot codes for one ADM1 unit, in output order
    area(adm1, slot, row)    harvested area (ha) of that slot in a spam-cells row
    water(adm1, slot, row)   "R" or "I"
    management(adm1, slot, water, x, y)
                       dict with plantingDate, nFertRateAct, nFertRateRec,
                       plantingDensity and cultivar {code, name}
    rooting_depth(cell5m, adm1, x, y)  optional; default ROOTING_DEPTH_CM (200)

A slot below --min-area-ha (default 25 ha, as for the US) is dropped; a cell with
no slot left is dropped. Records are validated against the engine schema.
"""
from __future__ import annotations

import argparse
import csv
import importlib.util
import json
import sys
from collections import defaultdict
from pathlib import Path

from tokki import paths
from tokki.units import regions as regions_mod

MIN_AREA_HA = 25.0


def load_module(path: Path):
    spec = importlib.util.spec_from_file_location(f"agronomy_{path.parent.parent.name}", path)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))      # let the module import its siblings
    try:
        spec.loader.exec_module(mod)
    finally:
        sys.path.pop(0)
    return mod


def read_ids(path) -> set[int]:
    if not path:
        return set()
    with open(path, newline="") as fh:
        return {int(r["cell5m"]) for r in csv.DictReader(fh)}


def validate(records, schema_path=paths.SCHEMA) -> int:
    try:
        import jsonschema
    except ImportError:
        print("  (jsonschema not installed; schema check skipped)")
        return 0
    schema = json.loads(Path(schema_path).read_text())
    item = schema.get("items", schema)
    v = jsonschema.Draft202012Validator(item) if hasattr(jsonschema, "Draft202012Validator") \
        else jsonschema.Draft7Validator(item)
    bad = 0
    for r in records:
        errs = list(v.iter_errors(r))
        if errs:
            bad += 1
            if bad <= 5:
                print(f"  schema: unit {r['unitId']} cell {r['cell5m']}: {errs[0].message}")
    return bad


def build(region: str, *, min_area: float = MIN_AREA_HA, exclude=(), out=None,
          lookup=None, cells_file=None) -> list[dict]:
    spec = regions_mod.get(region)
    iso3 = spec["iso3"]
    if "agronomy" not in spec:
        sys.exit(f"region {region!r} has no `agronomy:` entry in countries/{iso3}/regions.yml")
    agro = load_module(paths.country_dir(iso3) / spec["agronomy"])
    wanted = set(spec["adm1"])
    unknown = wanted - set(agro.ADM1.values())
    if unknown:
        sys.exit(f"{region}: ADM1 codes not defined in the agronomy module: {sorted(unknown)}")
    inputs = paths.inputs(iso3)
    src = Path(cells_file) if cells_file else inputs / agro.SPAM_CELLS
    out = Path(out) if out else inputs / f"unit-information-{region}.jsonl"
    lookup = Path(lookup) if lookup else inputs / "cell-region.csv"
    exclude = set(exclude)
    default_depth = getattr(agro, "ROOTING_DEPTH_CM", 200)
    depth_fn = getattr(agro, "rooting_depth", None)

    records, adm1_of = [], {}
    stats = defaultdict(lambda: [0, 0.0])
    unmapped = defaultdict(int)
    with open(src, newline="", encoding="utf-8") as fh:
        for r in csv.DictReader(fh):
            code = agro.ADM1.get(r["adm1"])
            if code is None:
                unmapped[r["adm1"]] += 1
                continue
            if code not in wanted:
                continue
            c5 = int(r["cell5m"])
            if c5 in exclude:
                continue
            x, y = float(r["x"]), float(r["y"])
            crops = []
            for slot in agro.slots(code):
                a = agro.area(code, slot, r)
                if a < min_area:
                    continue
                w = agro.water(code, slot, r)
                m = agro.management(code, slot, w, x, y)
                crops.append({
                    "code": slot,
                    "plantingDate": m["plantingDate"],
                    "area": round(a, 1),
                    "nFertRateAct": m["nFertRateAct"],
                    "nFertRateRec": m["nFertRateRec"],
                    "waterSupply": w,
                    "plantingDensity": m["plantingDensity"],
                    "cultivar": m["cultivar"],
                })
                s = stats[(code, slot)]
                s[0] += 1
                s[1] += a
            if not crops:
                continue
            depth = depth_fn(c5, code, x, y) if depth_fn else default_depth
            records.append({
                "unitId": len(records),
                "cell5m": c5,
                "x": x,
                "y": y,
                "soilProfileId": f"{agro.COUNTRY}{c5:08d}",
                "soilRootingDepth": int(depth),
                "crops": crops,
            })
            adm1_of[c5] = code
    if unmapped:
        names = ", ".join(f"{k!r} ({v})" for k, v in sorted(unmapped.items()))
        print(f"  note: ADM1 names with no code in the agronomy module (skipped): {names}")

    bad = validate(records)
    if bad:
        sys.exit(f"{bad} record(s) fail the schema; nothing written")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as fh:
        for rec in records:
            fh.write(json.dumps(rec) + "\n")

    rows = {}
    if lookup.is_file():
        with open(lookup, newline="") as fh:
            for r in csv.DictReader(fh):
                rows[int(r["cell5m"])] = (r["country"], r["adm1"])
    added = 0
    for c5, code in adm1_of.items():
        # An existing assignment wins: the US lookup comes from a spatial join on
        # Census state boundaries (assign_region), which can differ from MapSPAM's
        # ADM1 name for a few border cells. New cells take the MapSPAM-derived code.
        if c5 not in rows:
            rows[c5] = (agro.COUNTRY, code)
            added += 1
    with open(lookup, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["cell5m", "country", "adm1"])
        for c5 in sorted(rows):
            w.writerow([c5, *rows[c5]])

    print(f"wrote {out}: {len(records)} cells")
    print(f"updated {lookup}: {len(rows)} rows ({added} added)")
    print(f"\n{'ADM1':<6}{'slot':<6}{'cells':>8}{'area Mha':>11}")
    tot = defaultdict(float)
    for (code, slot) in sorted(stats):
        n, a = stats[(code, slot)]
        tot[slot] += a
        print(f"{code:<6}{slot:<6}{n:>8}{a / 1e6:>11.3f}")
    print()
    for slot in sorted(tot):
        print(f"TOTAL {slot:<4} {tot[slot] / 1e6:.3f} Mha")
    return records


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("region")
    ap.add_argument("--cells", help="spam-cells csv (default: the module's SPAM_CELLS)")
    ap.add_argument("--min-area-ha", type=float, default=MIN_AREA_HA)
    ap.add_argument("--exclude", action="append", default=[], metavar="CSV",
                    help="csv with a cell5m column of cells to leave out (repeatable)")
    ap.add_argument("--out")
    ap.add_argument("--lookup")
    a = ap.parse_args(argv)
    ex = set()
    for f in a.exclude:
        ex |= read_ids(f)
    build(a.region, min_area=a.min_area_ha, exclude=ex, out=a.out, lookup=a.lookup,
          cells_file=a.cells)
    return 0


if __name__ == "__main__":
    sys.exit(main())
