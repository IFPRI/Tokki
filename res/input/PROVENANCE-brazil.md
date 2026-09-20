# Brazil input data — provenance and known gaps

Generated 2026-09-20. Everything here describes `unit-information-brazil-core.jsonl`,
`BR.SOL`, `spam-cells-bra.csv` and `res/weather/1995-2025_bra-mzsb/`.

## ⚠ Crop areas are from SPAM **2010**, not SPAM 2020

The US table is built on MapSPAM 2020. The Brazilian one is **not**: the SPAM 2020
download on Harvard Dataverse (`doi:10.7910/DVN/SWPENT`) is behind a mandatory
guestbook form that cannot be satisfied from a script —

```
{"status":"ERROR","message":"You may not download this file without the
 required Guestbook response for guestbookID 380."}
```

so `spam2010v2r0` (`doi:10.7910/DVN/PRFF8V`, no guestbook) was used to get the
pipeline built and tested end to end.

**This is a stopgap and it matters.** Brazilian soybean area grew by roughly half
between 2010 and 2020 and safrinha maize expanded faster still, most of it in
exactly the states modelled here. Areas, and therefore every area-weighted
aggregate, are understated and their geographic distribution is out of date.

To fix: download `spam2020V2r2_global_harvested_area.csv.zip` through a browser
(accepting the guestbook), unzip it, and re-run

```bash
python3 prep/spam_cells.py --iso3 BRA --harvested <dir> --out res/input/spam-cells-bra.csv
python3 prep/build_brazil_input.py --region brazil-core
python3 prep/build_sol.py --input res/input/unit-information-brazil-core.jsonl \
    --prefix BR --country BRA --out res/input/BR.SOL
```

Note SPAM 2020 on Dataverse is now **V2r2**, while the US table was built from
V2r0, so the two are still not the same release even once this is done.

## What each input is

| Input | Source | Notes |
|---|---|---|
| Cell set, crop area, irrigated/rainfed | MapSPAM (2010 — see above) | Cell kept when maize or soybean harvested area ≥ 25 ha, the same rule as the US |
| State (UF) | MapSPAM `name_adm1` | Cross-checkable against IBGE `BR_UF_2022` |
| MZ / MZ2 area split | CONAB first- vs second-crop area shares, `prep/br_agronomy.py` | Applied as one fixed share per state — see the limitation below |
| Sowing dates, N rates, plant population, cultivars | Literature (CONAB calendar, ZARC, Embrapa) — `prep/br_agronomy.py` | **Not** survey data; the US equivalents come from USDA NASS |
| Soil | ISRIC SoilGrids v2, 1 km aggregate; hydraulics via Saxton & Rawls (2006) | `prep/build_sol.py`, `prep/soil_pedotransfer.py` |
| Weather | NASA POWER daily, 1995–2025 | 16,095 cells; TMAX/TMIN/RAIN on the 0.5×0.625° grid, SRAD on the 1° grid |

## Known gaps, in rough order of how much they matter

1. **Soybean cultivars are structurally wrong for the tropics.** The generic
   `M GROUP n` cultivars are parameterised on temperate germplasm and carry no
   long-juvenile trait, which is what makes soybean viable at low latitude. The
   smoke run shows the symptom: Mato Grosso soybean at 1.8–2.8 t/ha against a
   real ~3.3 t/ha. Fixing this means deriving CSDL/PPSEN/EM-FL coefficients
   against Brazilian trial data, not rescaling output.
2. **Maize cultivars carry the US calibration.** First-crop maize comes out at
   9–14 t/ha against a Brazilian reality nearer 5–8. The same non-transfer was
   seen in the Bolivia clone. Recalibrate before reporting yield levels.
3. **Crop areas are 2010** (above).
4. **The MZ/MZ2 split is one fixed share per state.** In reality it varies within
   a state with soybean harvest timing, and it has risen steeply over time — so a
   share fixed at recent levels badly misrepresents the 1990s end of the hindcast.
5. **Rooting depth is a flat 200 cm placeholder.** The US uses SSURGO's depth to
   the restrictive layer; Brazil has no open equivalent. Cerrado Latossolos are
   physically deep but aluminium toxicity restricts effective rooting in unlimed
   subsoil, so 200 cm likely overstates available water and understates drought.
6. **Weather files carry `ELEV = -99`.** The US files have real elevations.
   Elevation enters ET through atmospheric pressure. Filling it needs no refetch
   — only the `.WTH` header lines change.
7. **Safrinha maturity looks short.** The generic SHORT SEASON cultivar matures in
   ~83 days in the smoke run, against 110–130 typical of a *precoce* hybrid.

## Campaign labelling (southern hemisphere)

A season is labelled by its **sowing** year. Soybean sown October 2020 and the
safrinha maize sown after it in February 2021 are one agricultural campaign but
are labelled 2020 and 2021. Downstream aggregation must pair `MZ2` in year Y with
`SB` in year Y−1 to reconstruct a campaign.
