# RDA study area (defined 2026-11-30)

The RDA project partner asked for three crops in five countries. No finer geography was
given, so every area is defined by **MapSPAM 2020 V2r2** harvested area: a 5-arcminute cell
is in if the crop has at least 25 ha there (the threshold the US table has always used).
Bolivia belongs to a separate project and is not part of this set.

| Crop | Country | Scope | Region / config | Cells | Area (Mha) |
|---|---|---|---|---|---|
| Maize, soybean | USA | ND MN WI SD IA NE KS MO AR IL IN OH | `usa-mzsb` | 26,322 | MZ 27.56, SB 27.40 |
| Maize, soybean | Brazil | national | `brazil` | 44,856 | MZ 5.15, MZ2 12.70, SB 37.33 |
| Maize, soybean | Argentina | national | `argentina` | 9,519 | MZ 3.10, MZ2 4.58, SB 11.80, SB2 4.75 |
| Wheat | USA | WA KS OK CO MT TX OH IL IN MI WI OR SD ID NE | `usa-wheat` | 22,636 | WH 10.70 |
| Wheat | Australia | national | `australia` | 5,689 | WH 10.95 |
| Wheat | Ukraine | national, as MapSPAM delineates it | `ukraine` | 10,319 | WH 6.83 |

Run any of them with `bin/tokki countries/<iso3>/configs/<region>.yml`.

## What each input is

| Input | USA maize/soy | Everything else |
|---|---|---|
| Cells, area, water regime | MapSPAM 2020 V2r2 (the validated CONUS table, cut to 12 states) | MapSPAM 2020 V2r2 via `tokki.spam.spam_cells`; a crop is irrigated if over half its area is |
| Management (sowing date, N, population) | NASS surveys (see countries/usa) | `countries/<iso3>/prep/agronomy.py` (US wheat: `wheat_agronomy.py`, NASS sowing dates and N) |
| Cultivars | calibrated generic lines | country overlays in `countries/<iso3>/calibration`, **preliminary** (2026-12) |
| Soils | SSURGO-based `US.SOL` | SoilGrids-for-DSSAT 10 km (`tokki.soil.extract_sol`); US wheat cells outside the maize/soy set get these too |
| Weather | NASA POWER 1995–2025 | NASA POWER 1995–2025 (`tokki.weather.power`) |

Tables are built by `python -m tokki.units.build_units <region>` from each country's agronomy
module, except `usa-mzsb`, which is cut losslessly from the existing CONUS table with
`python -m tokki.units.subset_region usa-mzsb`.

## Seasons and crop slots

- **Second seasons.** Brazil: `MZ2` = safrinha after soybean. Argentina: `MZ2` = late-sown
  maize, `SB2` = second soybean after wheat. MapSPAM has one layer per crop, so the split comes
  from fixed state or provincial shares in the agronomy module. Each slot is simulated on its
  own; aggregate by the output's `CropSlot`.
- **Wheat habit (user decision).** One type per country: winter wheat in the USA and Ukraine,
  spring wheat sown in autumn in Australia. US spring wheat (MT, SD, ID, WA) is folded into
  winter wheat. Cultivars, all stock DSSAT lines: NEWTON (US hard red winter) for winter
  wheat, Yecora Rojo (low-vernalisation spring) for Australia.
- **1 January.** US/Ukrainian winter wheat and all southern-hemisphere summer crops cross the
  year: labelled by sowing year, sowing years 1995–2024, weather to 2025. Australian wheat does
  not cross the year.

## What is solid and what is not

- **Solid:** the cell sets and areas (MapSPAM), the weather (NASA POWER), the US maize/soybean
  table (survey-based, NASS-validated), and US wheat sowing dates and N rates (NASS).
- **First-pass defaults:** every management value for Brazil outside the five core states,
  Argentina, Australia and Ukraine, and US wheat plant populations and recommended N. Each
  module's docstring names its sources and ranges.
- **Preliminary calibration (1차 보정, 2026-12):** US wheat, Brazil, Argentina, Australia and
  Ukraine. Levels fitted to 2020-detrended official yields, 2005-19, within about +/-5% (national);
  2020-24 hold-out runs low (drought response) and regional patterns remain (US wheat PNW, KS/AR
  maize). Run with the `*-prelim.yml` configs. Label results preliminary.
- **Placeholders:** rooting depth is 200 cm wherever SSURGO is not available (all SoilGrids
  10 km profiles are 200 cm deep). That overstates plant-available water, most of all in
  Australia.

## Engine change

`SB2` is a new crop slot (schema enum and a ±20-day sowing window, like `MZ2`). Wheat (`WH`)
needed no engine change. Smoke tests now cover `usa-wheat`, `usa-wheat-1999`, `arg`, `aus` and `ukr`.

**Thread-safety fix (affects every country).** The SNX writers and `ExeRunner` shared static
`java.text.DecimalFormat` objects across worker threads. `DecimalFormat` is not thread-safe, so
now and then a file name (`TOUCAN{tt}.SNX`) or an SNX value (date, rate, coordinate) came out
garbled and DSSAT ran a stale or wrong experiment, with no error logged. The `usa-wheat` smoke
test caught it: with 4 threads, 2 of 7 runs lost a season or used the wrong flowering date;
single-threaded runs and repeated DSSAT runs on the same files were always identical. Each
thread now gets its own formatter (`ThreadSafeFormat`), and the shared cultivar cache is a
`ConcurrentHashMap`. After the fix: 20/20 `usa-wheat` runs and 3 full suites identical.
Results from earlier multi-threaded runs may contain a few such silent errors; how many is not
known.

**Year-rollover fix (seasons sown in 1999).** `SnxWriterSeasonalRuns` wrote the next-year part of
the harvest date as `yy + 1` without wrapping, so a 1999 sowing got `100ddd` instead of `00ddd`.
The extra digit shifted DSSAT's fixed columns and the harvest percentage (HPC) was read as 10%:
wheat (CSCER, where HPC is applied to HWAH) sown in 1999 came out at exactly 1/10 of HWAM, with no
error logged. Maize and soybean were not affected. The rice flood-irrigation year had the same
missing wrap and also lacked zero padding. Both now use `(yy + 1) % 100` with two digits. The
`usa-wheat-1999` smoke test (1 Kansas cell, sown 1998–1999) fails on the old code (HWAH 399 vs
3991). Wheat runs from before the fix are wrong for 1999 sowings.

**Irrigated water table removed (2026-12-03).** Irrigated runs used to start with a managed water
table at half the rooting depth (ICWD). DSSAT feeds a managed table with unlimited lateral inflow,
so irrigated seasons drained 6,000-24,000 mm and leached 30-180 kg N/ha; irrigated yields came out
below rainfed (US maize 6.7 vs 8.3 t/ha median, US wheat 1.0 vs 4.1). The default is now no water
table (`irrigatedWaterTableDepth: -99`); `0` restores the old behaviour. Rice keeps the old table
(not yet re-examined). Rainfed rows are unchanged. The US maize/soybean calibration was fitted with
the old behaviour and must be re-checked; earlier runs with irrigated cells are affected.

**Atmospheric CO2 by year (2026-12-05).** Every run used the first sowing year's CO2 for all
years (a 1995-2025 run had ~361 ppm throughout), and `engine/static/CO2048.csv` was DSSAT's stock
table, which follows a projection 24 ppm above the Mauna Loa record by 2025. Each season now gets
its own year's annual mean, from a table rebuilt from NOAA monthly observations (to 2026-10, then
+2.63 ppm/yr) by `tokki/weather/co2_table.py`. Runs from before this date are flat-CO2.

**Sowing-date scan settings (2026-12-05).** The scan thresholds can be set per crop slot in a
config (`plantingScan:`, see `countries/defaults.yml`) and per crop entry in the unit-information
table (`plantingScan` object; the entry wins over the config, which wins over the built-in values).
A new optional pre-wetting test requires a set amount of rain since a start day before an onset
counts. Brazilian soybean: 80 mm since 15 September, fitted to IMEA weekly sowing progress for Mato
Grosso 2012-2025 (`countries/bra/analysis/sowing_fit.py`; the built-in rule sowed 24 days early).
Per-entry settings are stamped by agro-ecological zone: `tokki.units.zones` classifies each cell
from its own weather (thermal regime x length of growing period, GAEZ/HarvestChoice-style) and
`tokki.units.planting_rules` applies `countries/<iso3>/planting-rules.yml` (output `<table>-pr`).

**Brazilian soybean refit (2026-12-05).** With the CO2 fix and the new sowing rule, Brazilian
soybean ran +21% above detrended official yields in 2005-19 (`bra-prelim-co2-sow`). The SBGRO
MG 5-9 LFMAX in `countries/bra/calibration` were scaled x0.82 (fitted on the 12% calibration
subset, 2005-19 only): full run `bra-prelim-s2` gives SB bias -0.1% (2005-19) and -13.6% (holdout
2021-25), national anomaly r 0.80. Maize slots are unchanged.

**How RDA scores tercile forecasts (confirmed 2026-12-07).** For year t, z = (yield − Olympic mean of
the previous five years, i.e. their mean without the highest and lowest) / SD of the same five years;
below if z < −0.43, above if z > +0.43, otherwise normal. No detrending inside the window; the model is
scored against its own simulated baseline. Because the baseline sits about three years back, observed
series that rise with technology land in "above" more often, while the model has no technology trend.
`tokki.analysis.rda_tercile` implements the scoring and an optional trend for the simulated series
(linear fit to the observed series using earlier years only). `obs_compare` reports `rda_hit`,
`rda_hit_trend` and `rda_chance` (classes are unequal, so chance is not 1/3);
`python -m tokki.analysis.rda_tercile <analysis-obs dir>` scores national, admin1 and admin levels;
`forecast_pilot --obs-dir ... --obs-slot ...` writes the forecast call with the trend (`rda_trend`).

**N rate field.** With `useRecommendedNitrogenFertilizerRateOverride: 1` (the default) the engine
applies each crop's `nFertRateRec`; `nFertRateAct` is carried but never used.

**Irrigated and rainfed entries in one cell (2026-12-04).** A cell may now carry an irrigated
and a rainfed entry of the same crop slot, each with its own area. Summary files carry the
entry's recorded water supply (`_WS<I|R>` in the file name), the area join keys on it, and the
combined output has a `WaterSupply` column (smoke test `usa-split`). MapSPAM labels a whole cell
irrigated or rainfed (the dominant system), which put 96% of Nebraska maize area in the US table
under irrigation against 54% in the Census of Agriculture. `countries/usa/prep/nass_irrigation_split.py`
splits each US maize/soybean entry by the irrigated share of harvested acres in its county (Census
2017 and 2022 mean; withheld counties take the state residual share; parts under 5% are folded
into the other entry) and writes `<table>-nassirr.jsonl`. The new entry takes the state's modal
N rate and density for its water supply. Shares after the split: NE maize 54%, NE soybean 44%,
KS maize 25%, AR soybean 77%; Corn Belt states 0-10%. Winter wheat (`WH`) is split the same way
(a withheld state figure, e.g. KS 2022, is filled from all-wheat irrigated acres): WA 82% -> 4%,
OR 93% -> 10%, ID 85% -> 42%, TX 13%, KS 4%.

**Management rules for the preliminary calibration** are applied by `tokki.units.table_rules`:
`act-n` (wheat: N = actual rate), `arg` (SB2 on the "2ND" soybean lines), `bra` (DKB 333B /
BRS1030 cultivars; Northeast first-crop maize at N 20 kg/ha and 3 plants/m2).

## Data notes

- **US wheat weather.** NASA POWER has no solar radiation for 12 point-days (10 dates,
  1995–2000) at some 1° grid points used by the new wheat cells (534 cell-days). They are
  linearly interpolated (`--fill-gaps 3`; every gap is a single day). The other sets have none.
- **US wheat rooting depth.** 16,811 cells take their own SSURGO depth from the maize/soybean
  table, 1,112 take the nearest same-state cell within 0.5° (noisy where SSURGO depths vary
  sharply between neighbours, e.g. 38–200 cm around the Palouse smoke cell, which gets 41 cm),
  and 4,713 fall back to 200 cm.
