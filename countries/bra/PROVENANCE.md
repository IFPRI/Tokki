# Brazil input data — provenance and known gaps

Rebuilt 2026-09-20 on MapSPAM 2020. Describes `unit-information-brazil-core.jsonl`,
`BR.SOL`, `spam-cells-bra.csv` and `res/weather/1995-2025_bra-mzsb/` — 19,678 cells,
all three sets reconciled to the same cell list.

| | maize (MZ) | safrinha (MZ2) | soybean (SB) |
|---|---|---|---|
| Area | 1.41 Mha | 10.94 Mha | 28.39 Mha |
| Cells | 8,406 | 13,877 | 18,399 |

Cells per state: MT 7,865 · GO 3,402 · RS 3,328 · MS 2,705 · PR 2,378.

As a sanity check, SPAM 2020 puts all-Brazil maize at 18.2 Mha and soybean at
37.4 Mha, against CONAB's ~19.9 and ~38.5 Mha for 2020/21.

## What each input is

| Input | Source | Notes |
|---|---|---|
| Cell set, crop area, irrigated/rainfed | **MapSPAM 2020 V2r2** (`doi:10.7910/DVN/SWPENT`), `~/Data/MapSPAM2020_v2r2` | Cell kept when maize or soybean harvested area ≥ 25 ha, the same rule as the US |
| State (UF) | MapSPAM `ADM1_NAME` | Cross-checkable against IBGE `BR_UF_2022` |
| MZ / MZ2 area split | CONAB first- vs second-crop area shares, `prep/br_agronomy.py` | One fixed share per state — see the limitations below |
| Sowing dates, N rates, plant population, cultivars | Literature (CONAB calendar, ZARC, Embrapa) — `prep/br_agronomy.py` | **Not** survey data; the US equivalents come from USDA NASS |
| Soil | ISRIC SoilGrids v2, 1 km aggregate; hydraulics via Saxton & Rawls (2006) | `prep/build_sol.py`, `prep/soil_pedotransfer.py` |
| Weather | NASA POWER daily, 1995–2025 | TMAX/TMIN/RAIN on the 0.5×0.625° grid, SRAD on the 1° grid |

Three cells were dropped because SoilGrids has no data there — they sit on open
water (two on Lagoa Mirim in RS, one on the Paraná river). The JSONL, `BR.SOL`,
`cell-region.csv` and the weather directory were all trimmed to match.

## SPAM release note

Both regions are now on SPAM 2020 **V2r2**. The US table was re-based from V2r0 on
2026-09-20 — see `PROVENANCE-usa.md`. The US irrigated/rainfed split moved
noticeably in that update (about 14% of maize cells changed regime), so US results
produced before that date are not comparable with results produced after it.

## Known gaps, in rough order of how much they matter

1. **Soybean cultivars are structurally wrong for the tropics.** The generic
   `M GROUP n` cultivars are parameterised on temperate germplasm and carry no
   long-juvenile trait, which is what makes soybean viable at low latitude.
   Fixing this means deriving CSDL/PPSEN/EM-FL coefficients against Brazilian
   trial data, not rescaling output.
2. **Maize cultivars carry the US calibration.** The smoke run puts Rio Grande do
   Sul first-crop maize at 10–15 t/ha against a Brazilian reality nearer 5–8. The
   same non-transfer was seen in the Bolivia clone. Recalibrate before reporting
   yield levels.
3. **The MZ/MZ2 split is one fixed share per state.** In reality it varies within
   a state with soybean harvest timing, and it has risen steeply over time — so a
   share fixed at recent levels badly misrepresents the 1990s end of the hindcast.
   Note also that MapSPAM reports a single 2020 maize area per cell; applying a
   2020-era split across a 1995–2024 hindcast holds area constant through three
   decades in which Brazilian cropping changed enormously.
4. **Rooting depth is a flat 200 cm placeholder.** The US uses SSURGO's depth to
   the restrictive layer; Brazil has no open equivalent. Cerrado Latossolos are
   physically deep but aluminium toxicity restricts effective rooting in unlimed
   subsoil, so 200 cm likely overstates available water and understates drought.
5. **Weather files carry `ELEV = -99`.** The US files have real elevations.
   Elevation enters ET through atmospheric pressure. Filling it needs no refetch —
   only the `.WTH` header lines change.
6. **Safrinha maturity looks short.** The generic SHORT SEASON cultivar matures in
   80–90 days in the smoke run, against 110–130 typical of a *precoce* hybrid.

## Campaign labelling (southern hemisphere)

A season is labelled by its **sowing** year. Soybean sown October 2020 and the
safrinha maize sown after it in February 2021 are one agricultural campaign but
are labelled 2020 and 2021. Downstream aggregation must pair `MZ2` in year Y with
`SB` in year Y−1 to reconstruct a campaign.

## Rebuilding

This section records how the September 2026 `brazil-core` inputs were built (paths as
they were then). The current commands, including the national `brazil` region and the
2026-11-30 switch to SoilGrids-for-DSSAT 10 km soils, are in README.md.

```bash
python3 prep/spam_cells.py --iso3 BRA \
    --harvested ~/Data/MapSPAM2020_v2r2/Global_CSV/<unzipped>/spam2020V2r2_global_harvested_area \
    --out res/input/spam-cells-bra.csv
python3 prep/build_brazil_input.py --region brazil-core   # now: python -m tokki.units.build_units brazil-core
python3 prep/build_sol.py --input res/input/unit-information-brazil-core.jsonl \
    --prefix BR --country BRA --out res/input/BR.SOL      # needs rasterio
python3 ~/Claude/brazil-weather/gen_weather_bra.py 3 2.0  # NASA POWER, ~25 min
```

If the cell set changes, all four outputs must be regenerated together and the
cell lists reconciled — the weather cache is keyed by coordinate so it survives,
but stale `.WTH` files for dropped cells are not removed automatically.
