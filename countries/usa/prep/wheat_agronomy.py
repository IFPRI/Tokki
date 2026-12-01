"""US winter wheat agronomy for tokki.units.build_units (region usa-wheat).

Unlike the US maize/soybean table, which carries a survey-built record per cell
(constructing_unit-information.md), the wheat table is built fresh from MapSPAM
2020 V2r2 plus state-level values:

plantingDate   NASS Crop Progress, median day of 50% planted 2010-2024
               (wheat-management.csv, from nass_wheat.py)
nFertRateAct   NASS Agricultural Chemical Use, winter wheat N per treated acre,
               mean of the 2015-2024 surveys (wheat-management.csv)
nFertRateRec   regional agronomic recommendations, rounded from land-grant
               guidance (Plains ~1.5-2 lb N per bushel of yield goal; PNW and the
               soft-red-winter East higher). Judgement values, not a survey.
plantingDensity  established plants/m2 by region: dryland Plains ~180 (seeding
               ~0.9 M seeds/acre), PNW ~220, the humid East ~300 (1.2-1.5 M/acre).
cultivar       NEWTON (IB0488), a Kansas hard red winter wheat, for every state.
               NOT calibrated: soft red winter wheat in the East and the PNW's
               high-yield white wheats are different germplasm.
soilRootingDepth  from the US maize/soybean table (SSURGO depth to restriction)
               where the cell is in it, else the nearest such cell in the same
               state within 0.5 deg, else 200 cm (the SoilGrids profile depth).

All wheat is modelled as winter wheat (user decision, 2026-11-30). Montana,
South Dakota, Idaho and Washington also grow spring wheat; that area is folded
into the winter-wheat slot. Winter wheat crosses 1 January (sowing-year labels;
weather to 2025 supports sowing years to 2024).
"""
import csv
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from tokki import paths

COUNTRY = "US"
SPAM_CELLS = "spam-cells-usa-wh.csv"
ROOTING_DEPTH_CM = 200

ADM1 = {
    "Alabama": "AL", "Arizona": "AZ", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Connecticut": "CT", "Delaware": "DE", "Florida": "FL", "Georgia": "GA", "Idaho": "ID",
    "Illinois": "IL", "Indiana": "IN", "Iowa": "IA", "Kansas": "KS", "Kentucky": "KY",
    "Louisiana": "LA", "Maine": "ME", "Maryland": "MD", "Massachusetts": "MA",
    "Michigan": "MI", "Minnesota": "MN", "Mississippi": "MS", "Missouri": "MO",
    "Montana": "MT", "Nebraska": "NE", "Nevada": "NV", "New Hampshire": "NH",
    "New Jersey": "NJ", "New Mexico": "NM", "New York": "NY", "North Carolina": "NC",
    "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK", "Oregon": "OR",
    "Pennsylvania": "PA", "Rhode Island": "RI", "South Carolina": "SC",
    "South Dakota": "SD", "Tennessee": "TN", "Texas": "TX", "Utah": "UT", "Vermont": "VT",
    "Virginia": "VA", "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI",
    "Wyoming": "WY", "District Of Columbia": "DC",
}

N_REC = {"plains": 100.0, "pnw": 120.0, "east": 125.0}
DENSITY = {"plains": 180.0, "pnw": 220.0, "east": 300.0}
CULTIVAR = {"code": "IB0488", "name": "NEWTON"}
DONOR_MAX_DEG = 0.5


@lru_cache(maxsize=1)
def _table():
    with open(Path(__file__).with_name("wheat-management.csv"), newline="") as fh:
        return {r["state"]: r for r in csv.DictReader(fh)}


@lru_cache(maxsize=1)
def _depths():
    """cell5m -> (x, y, depth, state) from the US maize/soybean table."""
    inputs = paths.inputs("usa")
    state = {}
    with open(inputs / "cell-region.csv", newline="") as fh:
        for r in csv.DictReader(fh):
            if r["country"] == "US":
                state[int(r["cell5m"])] = r["adm1"]
    out = {}
    with open(inputs / "unit-information.jsonl") as fh:
        for line in fh:
            r = json.loads(line)
            out[r["cell5m"]] = (r["x"], r["y"], r["soilRootingDepth"], state.get(r["cell5m"]))
    return out


@lru_cache(maxsize=None)
def _state_arrays(st):
    rows = [(x, y, d) for (x, y, d, s) in _depths().values() if s == st]
    return np.array(rows) if rows else None


def slots(state):
    return ["WH"]


def area(state, slot, row):
    return float(row["wh_area_ha"])


def water(state, slot, row):
    return row["wh_water"]


def management(state, slot, water, x, y):
    t = _table()[state]
    reg = t["region"]
    return {"plantingDate": int(t["plantingDate"]), "nFertRateAct": float(t["nFertRateAct"]),
            "nFertRateRec": N_REC[reg], "plantingDensity": DENSITY[reg],
            "cultivar": dict(CULTIVAR)}


def rooting_depth(cell5m, state, x, y):
    d = _depths().get(cell5m)
    if d is not None:
        return d[2]
    arr = _state_arrays(state)
    if arr is not None:
        dist = np.hypot(arr[:, 0] - x, arr[:, 1] - y)
        j = int(dist.argmin())
        if dist[j] <= DONOR_MAX_DEG:
            return int(arr[j, 2])
    return ROOTING_DEPTH_CM
