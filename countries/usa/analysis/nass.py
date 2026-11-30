"""USDA NASS QuickStats corn/soybean yields: fetch, cache, unit conversion.

Normalized table (one per level, "county" or "state"):
    CropCode, WYEAR, STUSPS, FIPS (county only, 5-digit), value_bu_ac, obs_kg_ha_dry

The API key is read from $NASS_API_KEY, else from ``NASS_API_KEY=`` in REPO/.env
(gitignored). Never commit the key.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

from tokki import paths

API = "https://quickstats.nass.usda.gov/api/api_GET/"
CROPS = {  # our crop code -> (NASS commodity, short_desc for grain yield in bu/acre)
    "MZ": ("CORN", "CORN, GRAIN - YIELD, MEASURED IN BU / ACRE"),
    "SB": ("SOYBEANS", "SOYBEANS - YIELD, MEASURED IN BU / ACRE"),
}

# NASS bu/acre at market moisture -> kg/ha dry matter (DSSAT HWAH basis).
KG_PER_BU = {"MZ": 25.4012, "SB": 27.2155}
MKT_MOIST = {"MZ": 0.155, "SB": 0.130}
HA_PER_AC = 0.404686

DEFAULT_CACHE = paths.cache("usa") / "nass"


def bu_ac_to_kg_ha_dry(crop, v):
    return v * KG_PER_BU[crop] / HA_PER_AC * (1 - MKT_MOIST[crop])


def kg_ha_dry_to_bu_ac(crop, v):
    return v / (KG_PER_BU[crop] / HA_PER_AC * (1 - MKT_MOIST[crop]))


def api_key() -> str | None:
    k = os.environ.get("NASS_API_KEY")
    if k:
        return k.strip()
    env = paths.REPO / ".env"
    if env.is_file():
        for ln in env.read_text().splitlines():
            if ln.strip().startswith("NASS_API_KEY="):
                return ln.split("=", 1)[1].strip().strip("'\"")
    return None


def _get(params: dict) -> list:
    """One QuickStats call with retry. Returns [] for QuickStats' 400 'no data'."""
    url = API + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=120) as r:
                return json.loads(r.read().decode())["data"]
        except urllib.error.HTTPError as e:
            if e.code == 400:
                return []
            time.sleep(3 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"NASS fetch failed: {params.get('commodity_desc')} "
                       f"{params.get('agg_level_desc')} {params.get('year')}")


def fetch(years, level: str, crops=("MZ", "SB"), key: str | None = None) -> pd.DataFrame:
    """Pull SURVEY annual final yields, all production practices, one call per
    crop x year (county pulls exceed the 50k-row cap over many years).
    Drops withheld values and county 'other/combined' pseudo-counties."""
    key = key or api_key()
    if not key:
        raise RuntimeError("no NASS API key: set NASS_API_KEY or add it to REPO/.env")
    rows = []
    for crop in crops:
        com, short = CROPS[crop]
        for yr in years:
            q = {"key": key, "source_desc": "SURVEY", "sector_desc": "CROPS",
                 "commodity_desc": com, "statisticcat_desc": "YIELD", "short_desc": short,
                 "agg_level_desc": level.upper(), "domain_desc": "TOTAL",
                 "reference_period_desc": "YEAR",
                 "prodn_practice_desc": "ALL PRODUCTION PRACTICES",
                 "year": str(yr), "format": "JSON"}
            for d in _get(q):
                try:
                    v = float(d["Value"].replace(",", ""))
                except ValueError:           # (D), (NA), ...
                    continue
                r = {"CropCode": crop, "WYEAR": int(d["year"]), "STUSPS": d["state_alpha"],
                     "value_bu_ac": v}
                if level == "county":
                    ansi = d.get("county_ansi", "").strip()
                    if not (len(ansi) == 3 and ansi.isdigit()):
                        continue
                    r["FIPS"] = d["state_fips_code"].zfill(2) + ansi
                rows.append(r)
            time.sleep(0.3)
    return _normalize(pd.DataFrame(rows), level)


def _normalize(df: pd.DataFrame, level: str) -> pd.DataFrame:
    """Accept the normalized schema or the legacy step4 cache (state_alpha, county_ansi)."""
    if "STUSPS" not in df and "state_alpha" in df:
        df = df.rename(columns={"state_alpha": "STUSPS"})
    if level == "county" and "FIPS" not in df:
        ok = df["county_ansi"].astype(str).str.match(r"^\d{3}$")
        df = df[ok].assign(FIPS=lambda x: x.state_fips_code.str.zfill(2) + x.county_ansi)
    df = df.dropna(subset=["value_bu_ac"]).copy()
    df["WYEAR"] = df["WYEAR"].astype(int)
    df["obs_kg_ha_dry"] = [bu_ac_to_kg_ha_dry(c, v) for c, v in zip(df.CropCode, df.value_bu_ac)]
    keep = ["CropCode", "WYEAR", "STUSPS"] + (["FIPS"] if level == "county" else []) + \
        ["value_bu_ac", "obs_kg_ha_dry"]
    return df[keep].reset_index(drop=True)


def load(level: str, years, cache_dir=DEFAULT_CACHE, allow_fetch: bool = True,
         crops=("MZ", "SB")) -> pd.DataFrame:
    """Cached NASS table for ``level``; fetch (and add to the cache) any requested
    crop-years that are missing, if allowed and a key is available."""
    cache = Path(cache_dir) / f"nass_{level}.parquet"
    have = _normalize(pd.read_parquet(cache), level) if cache.is_file() else None
    want = {(c, int(y)) for c in crops for y in years}
    got = set() if have is None else set(zip(have.CropCode, have.WYEAR))
    missing = sorted(want - got)
    if missing and allow_fetch and api_key():
        new = pd.concat([fetch(sorted({y for c2, y in missing if c2 == c}), level, [c])
                         for c in sorted({c for c, _ in missing})], ignore_index=True)
        have = new if have is None else pd.concat([have, new], ignore_index=True)
        cache.parent.mkdir(parents=True, exist_ok=True)
        have.to_parquet(cache, index=False)
    elif missing:
        yrs = sorted({y for _, y in missing})
        print(f"  NASS {level}: no data for {len(missing)} crop-years "
              f"({yrs[0]}-{yrs[-1]}) in {cache_dir}; not fetching")
    if have is None:
        raise FileNotFoundError(f"{cache} not found and fetching is disabled or has no key")
    return have[have.CropCode.isin(crops) & have.WYEAR.isin([int(y) for y in years])]
