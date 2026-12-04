# USA

Maize (`MZ`) and soybean (`SB`) on the MapSPAM 2020 V2r2 cell set (46,867 CONUS cells), with
management from USDA NASS, SSURGO and GAEZ. Calibrated against NASS county yields. Winter wheat
(`WH`) in fifteen states was added on 2026-11-30 for the RDA study area (preliminary calibration, 2026-12: `configs/usa-wheat-prelim.yml`).

| Config | Cells | Scope |
|---|---|---|
| `configs/cornbelt.yml` | 14,954 | Core Corn Belt (IA IL IN OH MO NE MN): 63.5% of US maize, 58.6% of soybean area. **Default production run.** |
| `configs/conus.yml` | 46,867 | Full CONUS, kept for national-scale validation |
| `configs/usa-mzsb.yml` | 26,322 | RDA maize/soybean area: ND MN WI SD IA NE KS MO AR IL IN OH (27.56 Mha MZ, 27.40 Mha SB) |
| `configs/usa-wheat.yml` | 22,636 | RDA wheat area: WA KS OK CO MT TX OH IL IN MI WI OR SD ID NE, winter wheat, 10.70 Mha. **Preliminary calibration** (`usa-wheat-prelim.yml`) |
| `configs/smoke.yml`, `smoke-slot.yml`, `smoke-wheat.yml`, `smoke-wheat-1999.yml` | 5 / 3 / 3 / 1 | Smoke tests (`tests/run_smoke.sh`); `smoke-wheat-1999` checks the 1999→2000 harvest-date rollover |

Read [PROVENANCE.md](PROVENANCE.md) for what the September 2026 MapSPAM 2020 re-base changed,
and [constructing_unit-information.md](constructing_unit-information.md) for the provenance of
every input column.

## Data (`data/usa/`, pulled with `python -m tokki.data_sync pull usa`)

- `inputs/unit-information.jsonl`: one object per cell with a nested list of crops (planting
  date, N rates, water supply, density, per-cell `cultivar`). `unit-information-cornbelt.jsonl`
  is its Corn Belt subset.
- `inputs/US.SOL`: soil profiles (ISRIC SoilGrids v2 + HC27), indexed by `soilProfileId`.
- `inputs/cell-gdd.csv`: climatological growing-season GDD per cell (maize cultivar choice).
- `inputs/cell-region.csv`: cell → state lookup used for region subsetting.
- `inputs/spam-cells-usa.csv`, `new-us-cells.csv`: MapSPAM extraction and the cells added by
  the 2020 re-base.
- `weather/1995-2025_usa-mzsb/`: NASA POWER daily, 51,469 files (a superset of the modelled cells).
- `raw/geo/`: Census county boundaries (`cb_2024_us_county_500k`).

## Rebuilding inputs

```bash
python -m tokki.spam.spam_cells --iso3 USA --harvested <spam harvested-area dir> --out data/usa/inputs/spam-cells-usa.csv
python countries/usa/prep/update_us_input.py        # re-base unit-information.jsonl on the new SPAM cells
python countries/usa/prep/extend_us_sol.py          # soil for newly included cells (nearest neighbour)
python -m tokki.cultivar.compute_gdd --input <new cells.jsonl> --append data/usa/inputs/cell-gdd.csv
python -m tokki.cultivar.stamp_cultivars data/usa/inputs/unit-information.jsonl
python -m tokki.units.assign_region --country US     # only when the cell set changes
python -m tokki.units.subset_region cornbelt
python -m tokki.units.export_gis                     # GIS QC view in data/usa/inputs/qc/
python -m tokki.data_sync manifest usa               # then commit the manifest and push
```

`prep/legacy/` is the original build from the wide NASS/MapSPAM CSV. Its source files are not
available any more; it is kept as the record of how the first US table was made.

## Wheat (added 2026-11-30)

The wheat table is built fresh from MapSPAM 2020 V2r2, not from the survey-built maize/soybean
record, by `python -m tokki.units.build_units usa-wheat --exclude countries/usa/excluded-cells.csv`
with `prep/wheat_agronomy.py`:

- **Sowing date:** NASS Crop Progress, median day of 50% planted 2010–2024, per state (DOY 262 WA
  to 289 IL/IN). **N applied:** NASS Agricultural Chemical Use, winter wheat, mean of 2015–2024
  surveys (IN and WI have none and take the eastern mean). Both are derived by
  `prep/nass_wheat.py` into `prep/wheat-management.csv`.
- **N recommended, plant population:** regional judgement values (Plains, PNW, East).
- **Cultivar:** NEWTON (IB0488, Kansas hard red winter) everywhere. Soft red winter wheat in the
  East and PNW white wheats are different germplasm. All wheat is winter wheat: spring wheat in
  MT, SD, ID and WA is folded in.
- **Soils:** the SSURGO-based `US.SOL` profile where the cell has one (17,524 of 22,636 cells);
  the other 5,112 cells, mostly west of the Corn Belt, get SoilGrids-for-DSSAT 10 km profiles,
  appended to `US.SOL`. Rooting depth comes from the maize/soybean table where the cell is in it,
  else the nearest same-state cell within 0.5°, else 200 cm.
- **Weather:** `1995-2025_usa-wh`, NASA POWER, one file per wheat cell. Sowing years 1995–2024.

## Cultivars

One climate-matched cultivar per cell, recorded in the input table:

```json
{ "code": "MZ", "plantingDate": 120, "...": "...", "cultivar": { "code": "990001", "name": "LONG SEASON" } }
```

- **Maize: growing-season GDD.** Corn is day-neutral, so relative maturity tracks accumulated
  heat. GDD is base 10 °C with a 30 °C cap, from planting to first fall frost, averaged over
  1995–2025 (`cell-gdd.csv`). Thresholds map it to LONG / MEDIUM / SHORT season.
- **Soybean: maturity-group zone by latitude** (photoperiod): `MG = (46 − lat)/2`, clamped to 0–8.

The calibrated coefficients are in `calibration/MZCER048.CUL` and `calibration/SBGRO048.CUL`.
Earlier calibration snapshots are in `data/usa/calibration-archive/`. To run an explicit set
of cultivars for other crops, flag them in the CUL with a trailing ` *`. The model runs the
cross-product of all flagged cultivars.

## Validation

`analysis/` compares runs with USDA NASS county and state yields. See `analysis/README.md`.
Legacy analysis outputs (v2–v7, national) are in `runs/usa/legacy/`.

## Known data issues (2026-11-30)

- **4 south-Texas cells removed (2026-11-30)**: 3318749, 3318750, 3318751, 3323070 had
  SRAD = -99 on every day of the weather set. The old generator anchored SRAD tiles on the
  temperature grid, so their 1° SRAD point (25.5°N) fell outside every tile. They are listed in
  `excluded-cells.csv`, which `prep/update_us_input.py` honours on rebuilds. Their weather files
  were taken out of `1995-2025_usa-mzsb` (now 51,469 files). Impact: 1,162 ha of rainfed maize
  in the CONUS table, none in the Corn Belt. `tokki.weather.power` can regenerate them with
  full SRAD if they are wanted back.
- About 1,900 cells have a few genuine POWER gap days written as -99. `--fill-gaps N`
  interpolates them; it is off by default to keep files identical to the published set.
- The 3,766 cells added in the 2026 re-base carry a header elevation copied from their donor
  cell, by a step that is not in the generator (see `tokki/weather/README.md`).
- `python -m tokki.cultivar.compute_gdd --validate` shows a +22.5 GDD bias against the stored
  `cell-gdd.csv`. The pre-refactor script gives the same number, so the table and the weather
  have drifted apart since the script's docstring was written.
