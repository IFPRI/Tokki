#!/usr/bin/env python3
"""Derive per-state winter wheat sowing dates and N rates from USDA NASS QuickStats.

    python countries/usa/prep/nass_wheat.py            # fetch (needs NASS_API_KEY) + write
    python countries/usa/prep/nass_wheat.py --offline  # rebuild from the cached raw pulls

Writes countries/usa/prep/wheat-management.csv (small, tracked in git), read by
countries/usa/prep/wheat_agronomy.py. Raw pulls are cached in data/usa/raw/nass/.

plantingDate  median over years of the day winter wheat reached 50% planted,
              linearly interpolated between weekly Crop Progress reports
              (SURVEY, WHEAT WINTER, PROGRESS, PCT PLANTED), 2010-2024.
nFertRateAct  mean of the Agricultural Chemical Use survey rates for winter wheat
              (FERTILIZER: (NITROGEN), LB / ACRE / YEAR, AVG; i.e. per treated
              acre), survey years 2015-2024, converted to kg/ha. A state with no
              survey takes the mean of its region.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from tokki import paths

sys.path.insert(0, str(paths.country_dir("usa") / "analysis"))
import nass  # noqa: E402

STATES = ["WA", "KS", "OK", "CO", "MT", "TX", "OH", "IL", "IN", "MI", "WI", "OR", "SD", "ID", "NE"]
REGION = {**{s: "plains" for s in ("KS", "OK", "TX", "CO", "NE", "SD", "MT")},
          **{s: "pnw" for s in ("WA", "OR", "ID")},
          **{s: "east" for s in ("OH", "IN", "IL", "MI", "WI")}}
RAW = paths.raw("usa") / "nass"
OUT = Path(__file__).with_name("wheat-management.csv")
LB_AC_TO_KG_HA = 1.12085


def fetch():
    RAW.mkdir(parents=True, exist_ok=True)
    base = dict(source_desc="SURVEY", commodity_desc="WHEAT", agg_level_desc="STATE",
                key=nass.api_key())
    if not base["key"]:
        sys.exit("no NASS_API_KEY; use --offline with the cached pulls")
    rows = []
    for yr in range(2010, 2025):
        rows += nass._get(dict(base, class_desc="WINTER", statisticcat_desc="PROGRESS",
                               unit_desc="PCT PLANTED", year=yr))
    pd.DataFrame(rows).to_csv(RAW / "winter-wheat-planting-progress.csv", index=False)
    rows = []
    for yr in range(2009, 2025):
        rows += nass._get(dict(base, domain_desc="FERTILIZER", statisticcat_desc="APPLICATIONS",
                               unit_desc="LB / ACRE / YEAR, AVG",
                               domaincat_desc="FERTILIZER: (NITROGEN)", year=yr))
    pd.DataFrame(rows).to_csv(RAW / "wheat-nitrogen-rates.csv", index=False)


def num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", ""), errors="coerce")


def derive():
    pp = pd.read_csv(RAW / "winter-wheat-planting-progress.csv")
    pp = pp[pp.state_alpha.isin(STATES)].copy()
    pp["v"] = num(pp.Value)
    pp["d"] = pd.to_datetime(pp.week_ending).dt.day_of_year
    half = {}
    for (st, yr), g in pp.groupby(["state_alpha", "year"]):
        g = g.sort_values("d")
        # weekly reports for one sowing season only (Aug-Dec); drops stray early rows
        g = g[g.d >= 213]
        if len(g) < 2 or g.v.max() < 50 or g.v.min() > 50:
            continue
        half.setdefault(st, []).append(float(np.interp(50, g.v.values, g.d.values)))

    fe = pd.read_csv(RAW / "wheat-nitrogen-rates.csv")
    fe = fe[(fe.class_desc == "WINTER") & fe.state_alpha.isin(STATES) & (fe.year >= 2015)].copy()
    fe["kg"] = num(fe.Value) * LB_AC_TO_KG_HA
    n_mean = fe.groupby("state_alpha").kg.mean()
    n_years = fe.groupby("state_alpha").year.apply(lambda s: " ".join(map(str, sorted(s))))

    rows = []
    for st in STATES:
        rows.append({"state": st, "region": REGION[st],
                     "plantingDate": int(round(np.median(half[st]))),
                     "planting_years": len(half[st]),
                     "nFertRateAct": round(float(n_mean[st]), 0) if st in n_mean else np.nan,
                     "n_survey_years": n_years.get(st, "")})
    df = pd.DataFrame(rows)
    reg = df.groupby("region").nFertRateAct.transform("mean").round(0)
    df["n_filled_from_region"] = df.nFertRateAct.isna()
    df["nFertRateAct"] = df.nFertRateAct.fillna(reg)
    df.to_csv(OUT, index=False)
    print(df.to_string(index=False))
    print(f"wrote {OUT}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    if not a.offline:
        fetch()
    derive()


if __name__ == "__main__":
    main()
