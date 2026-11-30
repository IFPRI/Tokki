#!/usr/bin/env python3
"""Re-base the US unit-information table on a newer MapSPAM release.

    python -m tokki.spam.spam_cells --iso3 USA --harvested <spam_dir> --out data/usa/inputs/spam-cells-usa.csv
    python countries/usa/prep/update_us_input.py            # -> data/usa/inputs/unit-information.jsonl

MapSPAM supplies three of the table's fields -- the cell set, `area`, and
`waterSupply`. Everything else (soil, rooting depth, planting date, fertiliser,
plant population) comes from USDA NASS, SSURGO and GAEZ via the original build
documented in countries/usa/constructing_unit-information.md, whose wide source CSV is not
in the repo. So rather than rebuild from scratch, this updates the SPAM-derived
fields in place and carries the rest across.

Two things that are easy to get wrong, and are handled here:

* **Water regime drives other fields.** `nFertRateRec` and `plantingDensity` are
  irrigation-specific for the states with significant irrigated acreage. A cell
  that flips rainfed->irrigated must therefore take that state's *irrigated* rate
  and population, not keep its old rainfed ones. Those three fields are re-derived
  from a (state, crop, waterSupply) lookup for every cell, not just for new ones.
* **A new cell has no history.** Cells that appear for the first time get their
  planting date and rooting depth from the nearest existing cell in the same
  state -- both vary smoothly over a 9 km grid -- and their fertiliser and
  population from the state lookup. They still need a soil profile, a GDD entry
  and weather, none of which this script can invent; it lists them so the
  follow-up builds have an explicit input.
"""
import argparse
import collections
import csv
import json
import os
import sys

from tokki import paths

SHP = str(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp")
INPUT_DIR = str(paths.inputs("usa"))
CROPS = ("MZ", "SB")


def modal(values):
    """Most common value; ties broken by taking the smallest for determinism."""
    c = collections.Counter(values)
    top = max(c.values())
    return sorted(v for v, n in c.items() if n == top)[0]


def state_join(cell_xy, tolerance_deg=0.15):
    """cell5m -> state postal code, by the same spatial join as assign_region.py."""
    import warnings
    import geopandas as gpd
    warnings.filterwarnings("ignore", message="Geometry is in a geographic CRS")
    ids = list(cell_xy)
    pts = gpd.GeoDataFrame(
        {"cell5m": ids},
        geometry=gpd.points_from_xy([cell_xy[i][0] for i in ids],
                                    [cell_xy[i][1] for i in ids]),
        crs="EPSG:4326")
    poly = gpd.read_file(SHP)[["STUSPS", "geometry"]].to_crs("EPSG:4326")
    poly = poly.rename(columns={"STUSPS": "adm1"})
    j = gpd.sjoin(pts, poly, how="left", predicate="within").drop_duplicates("cell5m")
    out = dict(zip(j["cell5m"], j["adm1"]))
    missing = [c for c, v in out.items() if not isinstance(v, str)]
    if missing and tolerance_deg > 0:
        near = gpd.sjoin_nearest(pts[pts["cell5m"].isin(missing)], poly, how="left",
                                 max_distance=tolerance_deg).drop_duplicates("cell5m")
        for c, v in zip(near["cell5m"], near["adm1"]):
            if isinstance(v, str):
                out[c] = v
    return {c: v for c, v in out.items() if isinstance(v, str)}


def nearest_lookup(new_ids, cell_xy, donors):
    """For each new cell, the nearest donor cell (same state) -> donor cell5m."""
    import numpy as np
    out = {}
    by_state = collections.defaultdict(list)
    for c, st in donors.items():
        by_state[st].append(c)
    for st, ids in by_state.items():
        arr = np.array([cell_xy[c] for c in ids])
        targets = [c for c in new_ids if new_ids[c] == st]
        if not targets or not len(arr):
            continue
        t = np.array([cell_xy[c] for c in targets])
        # chunk so a big state does not allocate an enormous distance matrix
        for i in range(0, len(t), 512):
            blk = t[i:i + 512]
            d = ((arr[None, :, 0] - blk[:, None, 0]) ** 2
                 + (arr[None, :, 1] - blk[:, None, 1]) ** 2)
            for k, j in enumerate(d.argmin(axis=1)):
                out[targets[i + k]] = ids[j]
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--spam", default=os.path.join(INPUT_DIR, "spam-cells-usa.csv"))
    ap.add_argument("--old", default=os.path.join(INPUT_DIR, "unit-information.jsonl"))
    ap.add_argument("--out", default=os.path.join(INPUT_DIR, "unit-information.jsonl"))
    ap.add_argument("--lookup", default=os.path.join(INPUT_DIR, "cell-region.csv"))
    ap.add_argument("--min-area-ha", type=float, default=25.0)
    ap.add_argument("--report", default=os.path.join(INPUT_DIR, "new-us-cells.csv"),
                    help="cells needing a soil profile, GDD entry and weather")
    args = ap.parse_args()

    spam = {}
    for r in csv.DictReader(open(args.spam, newline="")):
        spam[int(r["cell5m"])] = r
    # Cells excluded on purpose (e.g. no usable weather) stay out on every rebuild.
    excluded_path = paths.country_dir("usa") / "excluded-cells.csv"
    excluded = {int(r["cell5m"]) for r in csv.DictReader(open(excluded_path, newline=""))} \
        if excluded_path.is_file() else set()
    dropped = [c for c in spam if c in excluded]
    for c in dropped:
        del spam[c]
    if dropped:
        print(f"excluded {len(dropped)} cells listed in {excluded_path}")
    old = {}
    for line in open(args.old):
        line = line.strip()
        if line:
            rec = json.loads(line)
            old[rec["cell5m"]] = rec
    print(f"SPAM cells {len(spam):,} | previous table {len(old):,}")

    cell_xy = {c: (float(r["x"]), float(r["y"])) for c, r in spam.items()}
    for c, rec in old.items():
        cell_xy.setdefault(c, (rec["x"], rec["y"]))
    state = state_join(cell_xy)
    print(f"located {len(state):,} of {len(cell_xy):,} cells")

    # (state, crop, waterSupply) -> representative management, from the old table
    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    for c, rec in old.items():
        st = state.get(c)
        if not st:
            continue
        for cr in rec["crops"]:
            for f in ("nFertRateAct", "nFertRateRec", "plantingDensity"):
                agg[(st, cr["code"], cr["waterSupply"])][f].append(cr[f])
                agg[(st, cr["code"])][f].append(cr[f])
    mgmt = {k: {f: modal(v) for f, v in d.items()} for k, d in agg.items()}

    new_ids = {c: state[c] for c in spam if c not in old and c in state}
    donors = {c: state[c] for c in old if c in state}
    nn = nearest_lookup(new_ids, cell_xy, donors) if new_ids else {}
    print(f"new cells {len(new_ids):,}; nearest-donor found for {len(nn):,}")

    # Planting date is per crop, so the donor has to be per crop too. A cell that
    # merely GAINS a crop it did not carry before is in the same position as a
    # brand-new cell for that crop: taking the date from the crop it already had
    # would hand maize a soybean sowing date, ~3 weeks late.
    nn_crop = {}
    for code in CROPS:
        have = {c for c, rec in old.items() if any(x["code"] == code for x in rec["crops"])}
        need = {}
        for c in spam:
            st = state.get(c)
            if st is None or c in have:
                continue
            key = "mz" if code == "MZ" else "sb"
            if float(spam[c][f"{key}_area_ha"]) >= args.min_area_ha:
                need[c] = st
        nn_crop[code] = nearest_lookup(need, cell_xy,
                                       {c: state[c] for c in have if c in state})
        print(f"  {code}: {len(need):,} cells need a donor planting date "
              f"({len(nn_crop[code]):,} matched)")

    records, report = [], []
    unit_id = 0
    stats = collections.Counter()
    for c5 in sorted(spam):
        st = state.get(c5)
        if st is None:
            stats["no_state"] += 1
            continue
        sp = spam[c5]
        prev = old.get(c5)
        donor = old.get(nn.get(c5)) if prev is None else prev
        if donor is None:
            stats["no_donor"] += 1
            continue

        crops = []
        for code in CROPS:
            key = "mz" if code == "MZ" else "sb"
            area = float(sp[f"{key}_area_ha"])
            if area < args.min_area_ha:
                continue
            water = sp[f"{key}_water"]
            m = mgmt.get((st, code, water)) or mgmt.get((st, code))
            if m is None:
                stats["no_mgmt"] += 1
                continue
            own = next((x for x in (prev["crops"] if prev else []) if x["code"] == code), None)
            if own is not None:
                pdate = own["plantingDate"]
            else:
                dcell = nn_crop[code].get(c5)
                dcrop = None
                if dcell is not None:
                    dcrop = next((x for x in old[dcell]["crops"] if x["code"] == code), None)
                if dcrop is None:
                    stats[f"no_pdate_donor_{code}"] += 1
                    continue
                pdate = dcrop["plantingDate"]
                stats[f"pdate_from_neighbour_{code}"] += 1
            if own is not None and own["waterSupply"] != water:
                stats[f"water_flip_{code}"] += 1
            crops.append({
                "code": code,
                "plantingDate": pdate,
                "area": round(area, 1),
                "nFertRateAct": m["nFertRateAct"],
                "nFertRateRec": m["nFertRateRec"],
                "waterSupply": water,
                "plantingDensity": m["plantingDensity"],
            })
        if not crops:
            continue

        records.append({
            "unitId": unit_id,
            "cell5m": c5,
            "x": round(float(sp["x"]), 4),
            "y": round(float(sp["y"]), 4),
            "soilProfileId": f"US{c5:08d}",
            "soilRootingDepth": donor["soilRootingDepth"],
            "crops": crops,
        })
        unit_id += 1
        if prev is None:
            report.append({"cell5m": c5, "x": sp["x"], "y": sp["y"], "adm1": st,
                           "donor_cell5m": nn.get(c5, ""),
                           "soilRootingDepth": donor["soilRootingDepth"]})

    with open(args.out, "w") as f:
        for r in records:
            f.write(json.dumps(r) + "\n")
    print(f"wrote {args.out}: {len(records):,} cells")

    with open(args.report, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["cell5m", "x", "y", "adm1",
                                          "donor_cell5m", "soilRootingDepth"])
        w.writeheader()
        w.writerows(report)
    print(f"wrote {args.report}: {len(report):,} cells still needing soil / GDD / weather")

    rows = {}
    if os.path.exists(args.lookup):
        for r in csv.DictReader(open(args.lookup, newline="")):
            if r["country"] != "US":
                rows[int(r["cell5m"])] = (r["country"], r["adm1"])
    for r in records:
        rows[r["cell5m"]] = ("US", state[r["cell5m"]])
    with open(args.lookup, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["cell5m", "country", "adm1"])
        for c in sorted(rows):
            w.writerow([c, rows[c][0], rows[c][1]])
    print(f"updated {args.lookup}: {len(rows):,} rows")

    for k in sorted(stats):
        print(f"  {k}: {stats[k]:,}")
    tot = collections.Counter()
    for r in records:
        for cr in r["crops"]:
            tot[cr["code"]] += cr["area"]
    for k in sorted(tot):
        print(f"  total {k}: {tot[k]/1e6:.2f} Mha")


if __name__ == "__main__":
    main()
