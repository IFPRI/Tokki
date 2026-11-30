# US input data — the MapSPAM 2020 V2r2 re-base

Updated 2026-09-20. `unit-information.jsonl` (CONUS) and the `cornbelt` subset cut
from it were re-based from MapSPAM 2020 **V2r0** onto **V2r2**, so the US and
Brazil now sit on the same SPAM release.

|  | V2r0 (before) | V2r2 (now) |
|---|---|---|
| CONUS cells | 47,707 | 46,871 |
| Maize | 33.48 Mha | 33.51 Mha |
| Soybean | 32.76 Mha | 32.76 Mha |
| Corn Belt cells | 15,030 | 14,954 |
| Corn Belt maize / soy | 21.26 / 19.18 Mha | 21.28 / 19.19 Mha |

National area barely moved. What moved is *where* and *how* it is farmed.

## What actually changed

**Irrigated/rainfed status flipped for 8,567 crop records** — 5,321 maize and 3,246
soybean, about 14% and 10% of each. This is V2r2's headline US change ("updated the
share of farming systems in the United States"). It is the change most likely to
move simulated yield, because water regime switches irrigation on or off.

Because `nFertRateRec` and `plantingDensity` are irrigation-specific in the states
with significant irrigated acreage, those were re-derived for **every** cell from a
(state, crop, waterSupply) lookup rather than carried across — a cell that flipped
to irrigated now takes its state's irrigated N rate and plant population. 4,229 and
3,977 records changed as a result.

**3,766 cells are new** and 4,602 dropped. The new cells hold 1.29 Mha, about 1.9%
of modelled area.

## How new cells were filled, and how much to trust it

MapSPAM supplies only the cell set, `area` and `waterSupply`. Everything else comes
from sources whose original build is not reproducible here (see
`constructing_unit-information.md`), so new cells were filled as follows.

| Field | How | Confidence |
|---|---|---|
| `nFertRateAct`, `nFertRateRec`, `plantingDensity` | state lookup, keyed on (state, crop, waterSupply) | high — these are state-level constants by construction |
| `plantingDate` | nearest existing cell **in the same state that grows that crop** | good — dates are state medians with spatial smoothing |
| `soilRootingDepth` | nearest existing cell | fair |
| soil profile | nearest existing cell's profile, copied under the new id/coords (`prep/extend_us_sol.py`) | fair — see below |
| GDD | computed from the cell's own new weather (`prep/compute_gdd.py`) | high |
| weather | fetched from NASA POWER for each new cell | high |

Donor distance is the thing to watch: 75% of new cells have a donor within 20 km and
91% within 50 km, but a thin tail reaches ~200 km. Only 0.03% of modelled crop area
sits in cells whose donor is beyond 50 km.

**Why soil was copied rather than rebuilt.** Rebuilding those cells from today's
SoilGrids does not match `US.SOL`: over a 300-cell sample the textures correlate
only ~0.6, with current SoilGrids running ~4 points higher in clay and ~8 lower in
sand. The pedotransfer is not the cause — Saxton & Rawls reproduces `US.SOL`'s
hydraulics from its own textures to within its 3-decimal rounding — the soil inputs
themselves have moved. Building 8% of cells on today's data would put them on a
visibly different basis from the neighbours they sit beside. Copying keeps the
library internally consistent, which matters more here than currency.

If the library is ever refreshed, rebuild **all** of it (`prep/build_sol.py --prefix US`)
and re-validate the US yield baseline; the soil difference is large enough to move it.

## Rebuilding

```bash
python3 prep/spam_cells.py --iso3 USA \
    --harvested <unzipped>/spam2020V2r2_global_harvested_area \
    --out res/input/spam-cells-usa.csv
python3 prep/update_us_input.py          # table + new-us-cells.csv + cell-region.csv
python3 prep/extend_us_sol.py            # copy soil profiles for the new cells
python3 ~/Claude/us-weather/gen_weather_us_new.py 3 2.0   # NASA POWER for new cells
python3 prep/compute_gdd.py --input <new cells>.jsonl --append res/input/cell-gdd.csv
python3 prep/stamp_cultivars.py res/input/unit-information.jsonl
python3 prep/subset_region.py cornbelt
```

`prep/spam_cells.py` takes the irrigated share from harvested area while the original
US build used physical area; these were checked and give an identical `I`/`R` class
for all 77,254 US cells, so the two are interchangeable here.

## Notes

`res/weather/1995-2025_usa-mzsb` (renamed from `…-47707`, which no longer matched
anything) holds 51,473 files — a superset. Weather for the 4,602 dropped cells was
kept rather than deleted, so a future release that re-includes them needs no refetch.

`US.SOL` likewise still holds all 51,473 profiles, including dropped cells.

## 2026-11-30: four cells removed

Cells 3318749, 3318750, 3318751 and 3323070 (Cameron County, south Texas) had NASA POWER solar
radiation missing on every day of `1995-2025_usa-mzsb`: the generator that built the set
anchored SRAD request tiles on the temperature grid, so their 1° SRAD grid point (25.5°N) fell
outside every tile. They were removed from `unit-information.jsonl` (46,871 → 46,867 cells;
1,162 ha rainfed maize, no soybean) and their `.WTH` files from the weather set (51,473 →
51,469). They are listed in `countries/usa/excluded-cells.csv`. `spam-cells-usa.csv`,
`new-us-cells.csv`, `cell-gdd.csv` and `cell-region.csv` still contain them, as source and
lookup records. No Corn Belt cell is affected. The 1,923 cells with a single missing SRAD day
were kept.
