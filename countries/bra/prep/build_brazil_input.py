#!/usr/bin/env python3
"""Assemble the Brazilian unit-information table from MapSPAM + countries/bra/prep/br_agronomy.py.

    python -m tokki.spam.spam_cells --iso3 BRA --harvested <spam_dir> \
        --out data/bra/inputs/spam-cells-bra.csv
    python countries/bra/prep/build_brazil_input.py --region brazil-core

writes `data/bra/inputs/unit-information-brazil-core.jsonl` and appends the cells to
`data/bra/inputs/cell-region.csv`.

The maize split is the part that has no US analogue. MapSPAM reports a single
maize area per cell spanning both seasons, so the first/second-crop division
comes from CONAB state shares (br_agronomy.MZ2_SHARE) applied uniformly within a
state. That is a strong assumption: the safrinha share in reality varies within a
state with the soybean harvest date and the length of the rainy season, and it
has risen steeply over time, so a share fixed at recent levels misrepresents the
early years of a long hindcast. It is recorded here rather than hidden because it
is the largest single source of structural error in the Brazilian area figures.
"""
import argparse
import csv
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import br_agronomy as agro   # noqa: E402  (sibling module in countries/bra/prep)

from tokki import paths  # noqa: E402
from tokki.units import regions as regions_mod  # noqa: E402

INPUT_DIR = str(paths.inputs("bra"))
MIN_AREA_HA = 25.0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--region", default="brazil-core")
    ap.add_argument("--cells", default=os.path.join(INPUT_DIR, "spam-cells-bra.csv"))
    ap.add_argument("--out", help="default: data/bra/inputs/unit-information-<region>.jsonl")
    ap.add_argument("--lookup", default=os.path.join(INPUT_DIR, "cell-region.csv"))
    ap.add_argument("--min-area-ha", type=float, default=MIN_AREA_HA)
    args = ap.parse_args()

    spec = regions_mod.get(args.region)
    if spec["country"] != "BR":
        sys.exit(f"{args.region} is not a Brazilian region")
    wanted = set(spec["adm1"])
    out_path = args.out or os.path.join(INPUT_DIR, f"unit-information-{args.region}.jsonl")

    if not os.path.exists(args.cells):
        sys.exit(f"{args.cells} not found — run tokki.spam.spam_cells --iso3 BRA first")

    records, lookup_rows = [], {}
    stats = {}
    unit_id = 0
    with open(args.cells, newline="") as f:
        for r in csv.DictReader(f):
            uf = agro.SPAM_ADM1_TO_UF.get(r["adm1"])
            if uf not in wanted:
                continue

            cell5m = int(r["cell5m"])
            mz_total = float(r["mz_area_ha"])
            sb_area = float(r["sb_area_ha"])

            # Split the single MapSPAM maize area into the two seasons.
            share = agro.MZ2_SHARE[uf]
            areas = {
                "MZ": mz_total * (1.0 - share),
                "MZ2": mz_total * share,
                "SB": sb_area,
            }

            crops = []
            for slot in agro.slots_for(uf):
                area = areas[slot]
                if area < args.min_area_ha:
                    continue
                # Safrinha follows the same field, hence the same water regime, as
                # the maize the cell already reports; soybean has its own.
                water = r["sb_water"] if slot == "SB" else r["mz_water"]
                code, name = agro.cultivar_for(uf, slot)
                crops.append({
                    "code": slot,
                    "plantingDate": agro.PLANTING_DOY[uf][slot],
                    "area": round(area, 1),
                    "nFertRateAct": agro.NITROGEN[slot]["act"],
                    "nFertRateRec": agro.NITROGEN[slot]["rec"],
                    "waterSupply": water,
                    "plantingDensity": agro.DENSITY[uf][slot],
                    "cultivar": {"code": code, "name": name},
                })
                s = stats.setdefault((uf, slot), [0, 0.0])
                s[0] += 1
                s[1] += area

            if not crops:
                continue

            records.append({
                "unitId": unit_id,
                "cell5m": cell5m,
                "x": float(r["x"]),
                "y": float(r["y"]),
                "soilProfileId": f"BR{cell5m:08d}",
                "soilRootingDepth": agro.DEFAULT_ROOTING_DEPTH_CM,
                "crops": crops,
            })
            lookup_rows[cell5m] = ("BR", uf)
            unit_id += 1

    with open(out_path, "w") as f:
        for rec in records:
            f.write(json.dumps(rec) + "\n")

    # Merge the Brazilian cells into the shared cell -> region lookup.
    rows = {}
    if os.path.exists(args.lookup):
        with open(args.lookup, newline="") as f:
            for r in csv.DictReader(f):
                if r["country"] != "BR":
                    rows[int(r["cell5m"])] = (r["country"], r["adm1"])
    rows.update(lookup_rows)
    with open(args.lookup, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell5m", "country", "adm1"])
        for c5 in sorted(rows):
            w.writerow([c5, rows[c5][0], rows[c5][1]])

    print(f"wrote {out_path}: {len(records)} cells")
    print(f"updated {args.lookup}: {len(rows)} rows total")
    print(f"\n{'UF':<4}{'slot':<6}{'cells':>8}{'area Mha':>11}")
    for (uf, slot) in sorted(stats):
        n, a = stats[(uf, slot)]
        print(f"{uf:<4}{slot:<6}{n:>8}{a/1e6:>11.3f}")
    tot = {}
    for (uf, slot), (n, a) in stats.items():
        tot[slot] = tot.get(slot, 0.0) + a
    print()
    for slot in sorted(tot):
        print(f"TOTAL {slot:<4} {tot[slot]/1e6:.3f} Mha")


if __name__ == "__main__":
    main()
