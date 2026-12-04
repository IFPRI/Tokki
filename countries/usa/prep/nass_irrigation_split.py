#!/usr/bin/env python3
"""Split each US maize/soybean/wheat cell into irrigated and rainfed entries by NASS Census county share.

    python countries/usa/prep/nass_irrigation_split.py unit-information-usa-mzsb \\
        [--mgmt-table unit-information-usa-mzsb] [--years 2017,2022] [--min-share 0.05]

Crops: MZ (corn for grain), SB (soybeans), WH (winter wheat; a withheld state irrigated figure
is filled from all-wheat irrigated acres times the winter share of wheat acres).

Why: MapSPAM labels a whole cell irrigated or rainfed for a crop (the dominant system), so
mostly-irrigated cells count all their area as irrigated. In Nebraska that puts ~82% of maize
area under irrigation against ~55-60% in the Census of Agriculture.

What it does, per crop entry of each cell:
  * share s = irrigated / total harvested acres of the cell's county (cell centre in the Census
    county polygon), averaged over the Census years given. Withheld (D) counties take their
    state's residual share: (state irrigated - disclosed counties' irrigated) /
    (state total - disclosed counties' total), else the state share.
  * the entry's area A becomes s*A irrigated + (1-s)*A rainfed. A part below --min-share of A
    is folded into the other, so cells in near-rainfed or near-irrigated counties stay single.
  * the new entry copies planting date and cultivar; nFertRateAct, nFertRateRec and
    plantingDensity come from the modal value for (state, crop, water supply) in --mgmt-table
    (the same lookup as update_us_input.py), else the entry's own values.
Writes DATA/usa/inputs/<table>-nassirr.jsonl (unitIds unchanged; an engine that keys outputs
on water supply is required, see ThreadSeasonalRuns "_WS") and prints state irrigated shares
before and after. Needs NASS_API_KEY (environment or REPO/.env; never commit it). Census JSON
is cached in DATA/usa/raw/nass-census/.
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
from pathlib import Path

import geopandas as gpd
import pandas as pd

from tokki import paths

_spec = importlib.util.spec_from_file_location(
    "nass", Path(__file__).resolve().parents[1] / "analysis" / "nass.py")
nass = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(nass)

SHORT = {  # crop: (commodity, irrigated short_desc, total short_desc)
    "MZ": ("CORN", "CORN, GRAIN, IRRIGATED - ACRES HARVESTED", "CORN, GRAIN - ACRES HARVESTED"),
    "SB": ("SOYBEANS", "SOYBEANS, IRRIGATED - ACRES HARVESTED", "SOYBEANS - ACRES HARVESTED"),
    "WH": ("WHEAT", "WHEAT, WINTER, IRRIGATED - ACRES HARVESTED", "WHEAT, WINTER - ACRES HARVESTED"),
    # all wheat: only fills a withheld state winter-wheat irrigated figure (e.g. KS 2022)
    "WHALL": ("WHEAT", "WHEAT, IRRIGATED - ACRES HARVESTED", "WHEAT - ACRES HARVESTED"),
}
ALT = {"WH": "WHALL"}


def fetch(crop, level, year, key, cache):
    f = cache / f"{crop.lower()}_{level.lower()}_{year}.json"
    if f.exists():
        return json.loads(f.read_text())
    com, irr, tot = SHORT[crop]
    rows = []
    for var, short in {"irr": irr, "tot": tot}.items():
        q = {"key": key, "source_desc": "CENSUS", "sector_desc": "CROPS", "commodity_desc": com,
             "short_desc": short, "agg_level_desc": level, "domain_desc": "TOTAL",
             "year": str(year), "format": "JSON"}
        for d in nass._get(q):
            ansi = d.get("county_ansi", "").strip()
            if level == "COUNTY" and not (len(ansi) == 3 and ansi.isdigit()):
                continue
            rows.append({"var": var, "st": d["state_fips_code"].zfill(2),
                         "fips": d["state_fips_code"].zfill(2) + ansi, "value": d["Value"]})
    f.write_text(json.dumps(rows))
    return rows


def county_shares(crop, years, key, cache):
    """FIPS -> irrigated share (mean over years), plus state-FIPS -> residual share."""
    per_year, resid_all = [], {}
    for y in years:
        c = pd.DataFrame(fetch(crop, "COUNTY", y, key, cache))
        s = pd.DataFrame(fetch(crop, "STATE", y, key, cache))
        for d in (c, s):
            # "(D)" = withheld -> NaN; a row that is absent altogether is filled below
            d["v"] = pd.to_numeric(d.value.str.replace(",", ""), errors="coerce")
        c = c.pivot_table(index=["st", "fips"], columns="var", values="v", aggfunc="first")
        c = c.reindex(columns=["irr", "tot"]).reset_index()
        present = {r["fips"] for r in fetch(crop, "COUNTY", y, key, cache) if r["var"] == "irr"}
        # a county reporting a total but no irrigated row at all has no irrigated acres
        c.loc[c.tot.notna() & ~c.fips.isin(present), "irr"] = 0.0
        s = s.pivot_table(index="st", columns="var", values="v", aggfunc="first")
        s = s.reindex(columns=["irr", "tot"])
        if crop in ALT:   # withheld state irrigated: all-crop irrigated x this crop's share of acres
            t = pd.DataFrame(fetch(ALT[crop], "STATE", y, key, cache))
            t["v"] = pd.to_numeric(t.value.str.replace(",", ""), errors="coerce")
            t = t.pivot_table(index="st", columns="var", values="v", aggfunc="first").reindex(columns=["irr", "tot"])
            fill = (t.irr * s.tot / t.tot).reindex(s.index)
            s["irr"] = s.irr.fillna(fill)
        s = s.fillna(0)
        disclosed = c.tot.notna() & c.irr.notna()
        resid = {}
        for st, row in s.iterrows():
            d = c[(c.st == st) & disclosed]
            ri, rt = row.irr - d.irr.sum(), row.tot - d.tot.sum()
            resid[st] = min(max(ri / rt, 0.0), 1.0) if rt > 0 and ri >= 0 else (
                row.irr / row.tot if row.tot > 0 else 0.0)
        c["share"] = (c.irr / c.tot).where(c.tot > 0).clip(0, 1)
        per_year.append(c.set_index("fips").share)
        for st, v in resid.items():
            resid_all.setdefault(st, []).append(v)
    share = pd.concat(per_year, axis=1).mean(axis=1)    # NaN only where every year is withheld
    return share.dropna().to_dict(), {st: sum(v) / len(v) for st, v in resid_all.items()}


def modal(values):
    c = collections.Counter(values)
    top = max(c.values())
    return sorted(v for v, n in c.items() if n == top)[0]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("table")
    ap.add_argument("--mgmt-table", help="default: TABLE without -calib")
    ap.add_argument("--years", default="2017,2022")
    ap.add_argument("--min-share", type=float, default=0.05)
    a = ap.parse_args(argv)
    key = nass.api_key()
    if not key:
        raise SystemExit("no NASS API key: set NASS_API_KEY or add it to REPO/.env")
    years = [int(y) for y in a.years.split(",")]
    cache = paths.raw("usa") / "nass-census"
    cache.mkdir(parents=True, exist_ok=True)
    inp = paths.inputs("usa")

    load = lambda t: [json.loads(ln) for ln in open(inp / f"{t}.jsonl") if ln.strip()]  # noqa: E731
    recs, mrecs = load(a.table), load(a.mgmt_table or a.table.replace("-calib", ""))
    crops_here = sorted({cr["code"] for r in recs for cr in r["crops"]} & (set(SHORT) - set(ALT.values())))

    cty = gpd.read_file(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp")[
        ["GEOID", "STATEFP", "STUSPS", "geometry"]].to_crs("EPSG:4326")
    cells = {r["cell5m"]: (r["x"], r["y"]) for r in recs + mrecs}
    ids = list(cells)
    pts = gpd.GeoDataFrame({"cell5m": ids}, crs="EPSG:4326",
                           geometry=gpd.points_from_xy([cells[i][0] for i in ids], [cells[i][1] for i in ids]))
    j = gpd.sjoin(pts, cty, how="left", predicate="within").drop_duplicates("cell5m").set_index("cell5m")
    miss = j.GEOID.isna()
    if miss.any():   # centre in water / just outside: nearest county
        near = gpd.sjoin_nearest(pts[pts.cell5m.isin(j.index[miss])].to_crs("EPSG:5070"),
                                 cty.to_crs("EPSG:5070"), how="left").drop_duplicates("cell5m").set_index("cell5m")
        j.loc[miss, ["GEOID", "STATEFP", "STUSPS"]] = near[["GEOID", "STATEFP", "STUSPS"]]
    geo = j[["GEOID", "STATEFP", "STUSPS"]].to_dict("index")

    agg = collections.defaultdict(lambda: collections.defaultdict(list))
    for r in mrecs:
        st = geo[r["cell5m"]]["STUSPS"]
        for cr in r["crops"]:
            for f in ("nFertRateAct", "nFertRateRec", "plantingDensity"):
                agg[(st, cr["code"], cr["waterSupply"])][f].append(cr[f])
    mgmt = {k: {f: modal(v) for f, v in d.items()} for k, d in agg.items()}

    shares = {c: county_shares(c, years, key, cache) for c in crops_here}
    stats = collections.defaultdict(lambda: collections.Counter())
    src = collections.Counter()
    out = inp / f"{a.table}-nassirr.jsonl"
    with open(out, "w") as fh:
        for r in recs:
            g = geo[r["cell5m"]]
            crops = []
            for cr in r["crops"]:
                code = cr["code"]
                if code not in shares:
                    crops.append(cr)
                    continue
                cs, rs = shares[code]
                if g["GEOID"] in cs:
                    s, how = cs[g["GEOID"]], "county"
                else:
                    s, how = rs.get(g["STATEFP"], 0.0), "state-residual"
                src[(code, how)] += 1
                A = cr["area"]
                st = stats[(g["STUSPS"], code)]
                st["area"] += A
                st["irr_before"] += A if cr["waterSupply"] == "I" else 0
                if s < a.min_share:
                    s = 0.0
                elif s > 1 - a.min_share:
                    s = 1.0
                for w, part in (("I", s), ("R", 1 - s)):
                    if part <= 0:
                        continue
                    e = dict(cr, waterSupply=w, area=round(A * part, 1))
                    if w != cr["waterSupply"]:
                        e.update(mgmt.get((g["STUSPS"], code, w), {}))
                    crops.append(e)
                    if w == "I":
                        st["irr_after"] += A * part
                st["split"] += 0 < s < 1
                st["n"] += 1
            fh.write(json.dumps(dict(r, crops=crops)) + "\n")

    print(f"wrote {out}")
    print("share source:", dict(src))
    rows = [{"state": k[0], "crop": k[1], "entries": v["n"], "split": v["split"],
             "area_kha": v["area"] / 1e3, "irr_before_%": 100 * v["irr_before"] / v["area"],
             "irr_after_%": 100 * v["irr_after"] / v["area"]} for k, v in sorted(stats.items())]
    print(pd.DataFrame(rows).round(1).to_string(index=False))


if __name__ == "__main__":
    main()
