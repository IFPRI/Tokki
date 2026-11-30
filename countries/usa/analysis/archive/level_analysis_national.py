#!/usr/bin/env python3
"""County- and state-level model-vs-NASS yield comparison for a Tokki national run.

Reproduces the out_v7 format for the full 1995-2025 national run: aggregates the
5-arcmin pixel yields (area-weighted) to county and state, joins USDA NASS survey
yields (unit-harmonized to kg/ha dry matter), and computes per crop-year metrics.

Outputs (to OUT_DIR):
  sim_county.parquet / sim_state.parquet   - area-weighted simulated yields
  county_comparison.csv/.parquet           - sim vs NASS per county-crop-year
  state_comparison.csv/.parquet            - sim vs NASS per state-crop-year
  metrics_summary.csv                       - n, bias, MAE, RMSE, RRMSE, R2, slope
  README.md                                 - column + method documentation

Usage:
  NASS_API_KEY=... python3 scripts/level_analysis_national.py \
      [merged_output.csv] [out_dir]
"""
import os, sys, json, time, urllib.request, urllib.parse
import numpy as np, pandas as pd, geopandas as gpd, warnings
from tokki import paths  # migrated: paths via tokki.paths
warnings.filterwarnings("ignore")

BASE = str(paths.runs("usa") / "legacy" / "analysis")
CSV = sys.argv[1] if len(sys.argv) > 1 else \
    str(paths.runs("usa") / "legacy" / "tokki_combinedOutput_1785718679890.csv")
OUT_DIR = sys.argv[2] if len(sys.argv) > 2 else f"{BASE}/out_national"  # NB: default overwrites the legacy output
SHP = str(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp")
# migrated: the original read the V2r0 table (47,707 cells); today's file is V2r2
# (46,871 cells), so ~4,600 legacy cells have no coordinates here and are dropped.
UINFO = str(paths.inputs("usa") / "unit-information.jsonl")
KEY = os.environ.get("NASS_API_KEY") or next(  # migrated: also read REPO/.env
    l.split("=", 1)[1].strip() for l in open(paths.REPO / ".env") if l.startswith("NASS_API_KEY="))
os.makedirs(OUT_DIR, exist_ok=True)

# unit conversion: NASS bu/acre (market moisture) -> kg/ha DRY (DSSAT HWAH basis)
KG_PER_BU = {"MZ": 25.4012, "SB": 27.2155}
MKT_MOIST = {"MZ": 0.155, "SB": 0.130}
HA_PER_AC = 0.404686
def to_kg_ha_dry(crop, v):
    return v * KG_PER_BU[crop] / HA_PER_AC * (1 - MKT_MOIST[crop])

NASS = {"MZ": ("CORN", "CORN, GRAIN - YIELD, MEASURED IN BU / ACRE"),
        "SB": ("SOYBEANS", "SOYBEANS - YIELD, MEASURED IN BU / ACRE")}

# ---------------------------------------------------------------- load + join
print("loading merged output ...")
df = pd.read_csv(CSV, usecols=["CropCode", "WYEAR", "SoilProfileID", "HWAH", "Area_ha"])
for c in ["HWAH", "Area_ha", "WYEAR"]:
    df[c] = pd.to_numeric(df[c].astype(str).str.strip(), errors="coerce")
df["cell"] = pd.to_numeric(df.SoilProfileID.str[2:], errors="coerce")
df = df[(df.HWAH > 0)].dropna(subset=["HWAH", "Area_ha", "WYEAR", "cell"])
df["WYEAR"] = df.WYEAR.astype(int)

# cell -> lon/lat, then one spatial join of unique cells -> county
meta = {}
for ln in open(UINFO):
    r = json.loads(ln); meta[r["cell5m"]] = (r["x"], r["y"])
cells = pd.DataFrame([(c, *meta.get(c, (np.nan, np.nan))) for c in df.cell.unique()],
                     columns=["cell", "lon", "lat"]).dropna()
print(f"spatial-joining {len(cells)} cells to counties ...")
cnty = gpd.read_file(SHP)[["GEOID", "STUSPS", "NAME", "geometry"]].to_crs(4326)
cj = gpd.sjoin(gpd.GeoDataFrame(cells, geometry=gpd.points_from_xy(cells.lon, cells.lat), crs=4326),
               cnty, how="left", predicate="within")
cell2 = cj.set_index("cell")[["GEOID", "STUSPS", "NAME"]]
df = df.join(cell2, on="cell").dropna(subset=["GEOID"])
df = df.rename(columns={"GEOID": "FIPS", "NAME": "county"})

# ---------------------------------------------------------------- aggregate
def agg(keys):
    def wmean(x):
        w = x["Area_ha"].to_numpy()
        return np.average(x["HWAH"].to_numpy(), weights=w) if w.sum() > 0 else np.nan
    g = df.groupby(keys, observed=True)
    out = g.apply(lambda x: pd.Series({
        "sim_kg_ha_dry": wmean(x), "area_ha": x["Area_ha"].sum(), "n_pixels": x["cell"].nunique()
    })).reset_index()
    return out

print("aggregating to county and state ...")
sim_county = agg(["FIPS", "STUSPS", "county", "CropCode", "WYEAR"])
sim_state = agg(["STUSPS", "CropCode", "WYEAR"])
sim_county.to_parquet(f"{OUT_DIR}/sim_county.parquet")
sim_state.to_parquet(f"{OUT_DIR}/sim_state.parquet")

# ---------------------------------------------------------------- NASS pull
def _fetch(params):
    """One NASS call with retry/backoff. Returns [] for a genuine 'no data' 400;
    raises if it can't succeed (so failures are loud, never silently dropped)."""
    url = "https://quickstats.nass.usda.gov/api/api_GET/?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            return json.loads(urllib.request.urlopen(url, timeout=120).read().decode())["data"]
        except urllib.error.HTTPError as e:
            if e.code == 400:            # QuickStats returns 400 for empty result sets
                return []
            if e.code == 429 or e.code >= 500:
                time.sleep(3 * (attempt + 1)); continue
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"NASS fetch failed: {params.get('commodity_desc')} "
                       f"{params.get('agg_level_desc')} {params.get('year__GE')}-{params.get('year__LE')}")

def nass_pull(crop, level):
    com, short = NASS[crop]
    base = {"key": KEY, "source_desc": "SURVEY", "commodity_desc": com,
            "statisticcat_desc": "YIELD", "short_desc": short, "agg_level_desc": level,
            "format": "JSON",
            "reference_period_desc": "YEAR",              # final estimate, not in-season forecasts
            "prodn_practice_desc": "ALL PRODUCTION PRACTICES"}  # total, not irrig/non-irrig splits
    # State fits in one call; county exceeds the 50k-row cap over 31 years (and NASS
    # ignores year__LE), so county is pulled one year at a time. _fetch retries on
    # throttling so no call is silently dropped.
    queries = [dict(base, year__GE=1995, year__LE=2025)] if level == "STATE" \
        else [dict(base, year=yr) for yr in range(1995, 2026)]
    rows = []
    for q in queries:
        for r in _fetch(q):
            try:
                v = float(r["Value"].replace(",", "")); yr = int(r["year"])
            except Exception:
                continue
            if level == "STATE":
                rows.append((r["state_alpha"], yr, v))
            else:
                cc = r.get("county_code", "")
                if not cc.isdigit() or int(cc) >= 900:   # drop "other/combined" pseudo-counties
                    continue
                rows.append((r["state_fips_code"] + cc, r["state_alpha"], yr, v))
        time.sleep(0.4)
    if level == "STATE":
        return pd.DataFrame(rows, columns=["STUSPS", "WYEAR", "obs_kg_ha_dry"]).assign(
            obs_kg_ha_dry=lambda x: to_kg_ha_dry(crop, x.obs_kg_ha_dry), CropCode=crop)
    return pd.DataFrame(rows, columns=["FIPS", "STUSPS", "WYEAR", "obs_kg_ha_dry"]).assign(
        obs_kg_ha_dry=lambda x: to_kg_ha_dry(crop, x.obs_kg_ha_dry), CropCode=crop)

print("pulling NASS county + state (this takes a few minutes) ...")
nass_state = pd.concat([nass_pull(c, "STATE") for c in ("MZ", "SB")], ignore_index=True)
nass_county = pd.concat([nass_pull(c, "COUNTY") for c in ("MZ", "SB")], ignore_index=True)

# ---------------------------------------------------------------- compare
county_cmp = sim_county.merge(nass_county[["FIPS", "CropCode", "WYEAR", "obs_kg_ha_dry"]],
                              on=["FIPS", "CropCode", "WYEAR"], how="inner")
county_cmp = county_cmp[["FIPS", "STUSPS", "county", "CropCode", "WYEAR",
                         "sim_kg_ha_dry", "obs_kg_ha_dry", "area_ha", "n_pixels"]]
state_cmp = sim_state.merge(nass_state[["STUSPS", "CropCode", "WYEAR", "obs_kg_ha_dry"]],
                            on=["STUSPS", "CropCode", "WYEAR"], how="inner")
state_cmp = state_cmp[["STUSPS", "CropCode", "WYEAR",
                       "sim_kg_ha_dry", "obs_kg_ha_dry", "area_ha", "n_pixels"]]
for name, d in [("county_comparison", county_cmp), ("state_comparison", state_cmp)]:
    d.to_csv(f"{OUT_DIR}/{name}.csv", index=False)
    d.to_parquet(f"{OUT_DIR}/{name}.parquet")

# ---------------------------------------------------------------- metrics
def metrics(d):
    s, o = d.sim_kg_ha_dry.to_numpy(), d.obs_kg_ha_dry.to_numpy()
    n = len(d); err = s - o; obar = float(o.mean())
    rmse = float(np.sqrt(np.mean(err**2)))
    r = float(np.corrcoef(s, o)[0, 1]) if n > 1 and s.std() > 0 and o.std() > 0 else np.nan
    slope, icpt = (np.polyfit(o, s, 1) if n > 1 else (np.nan, np.nan))
    return pd.Series({"n": n, "obs_mean": obar, "sim_mean": float(s.mean()),
                      "bias_ME": float(err.mean()), "MAE": float(np.abs(err).mean()),
                      "RMSE": rmse, "RRMSE_pct": rmse / obar * 100 if obar else np.nan,
                      "r": r, "R2": r**2 if r == r else np.nan,
                      "slope": float(slope), "intercept": float(icpt)})

rows = []
for level, d in [("county", county_cmp), ("state", state_cmp)]:
    for crop in ("MZ", "SB"):
        dc = d[d.CropCode == crop]
        for yr in sorted(dc.WYEAR.unique()):
            m = metrics(dc[dc.WYEAR == yr]); m["level"] = level; m["CropCode"] = crop; m["WYEAR"] = yr
            rows.append(m)
        m = metrics(dc); m["level"] = level; m["CropCode"] = crop; m["WYEAR"] = "ALL"
        rows.append(m)
pd.DataFrame(rows).to_csv(f"{OUT_DIR}/metrics_summary.csv", index=False)

# ---------------------------------------------------------------- README
open(f"{OUT_DIR}/README.md", "w").write(f"""# County/State level analysis — national run

Source: `{os.path.basename(CSV)}` (Tokki national run, 47,707 cells, 1995-2025).
Generated by `scripts/level_analysis_national.py`. Yields are **kg/ha dry matter**.

## Files
- **county_comparison.csv / .parquet** — one row per county x crop x year where both
  model and NASS exist. Columns: FIPS, STUSPS, county, CropCode (MZ/SB), WYEAR,
  sim_kg_ha_dry (area-weighted pixel yield), obs_kg_ha_dry (NASS), area_ha, n_pixels.
- **state_comparison.csv / .parquet** — same at state level (STUSPS, CropCode, WYEAR, ...).
- **sim_county.parquet / sim_state.parquet** — the area-weighted simulated aggregates
  (all county/state x crop x year, before the NASS inner-join).
- **metrics_summary.csv** — per (level, CropCode, WYEAR and 'ALL') skill metrics:
  n, obs_mean, sim_mean, bias_ME (sim-obs), MAE, RMSE, RRMSE_pct, r, R2, slope, intercept.

## Units / conventions
- NASS bu/acre -> kg/ha dry: x {KG_PER_BU} kg/bu / {HA_PER_AC} ha/acre x (1 - moisture),
  moisture {MKT_MOIST}.
- sim_kg_ha_dry is DSSAT HWAH (already dry), area-weighted by pixel harvested area (Area_ha).
- NASS 'other/combined' pseudo-counties (county_code >= 900) are dropped.
""")

print(f"\nDONE -> {OUT_DIR}")
print(f"  county rows: {len(county_cmp):,}  state rows: {len(state_cmp):,}")
print("\n=== ALL-years metrics (level, crop): bias%, RRMSE%, R2, slope ===")
mm = pd.read_csv(f"{OUT_DIR}/metrics_summary.csv")
for _, r in mm[mm.WYEAR.astype(str) == "ALL"].iterrows():
    print(f"  {r.level:6s} {r.CropCode}: bias {(r.sim_mean-r.obs_mean)/r.obs_mean*100:+5.1f}%  "
          f"RRMSE {r.RRMSE_pct:4.1f}%  R2 {r.R2:.2f}  slope {r.slope:.2f}  (n={int(r.n)})")
