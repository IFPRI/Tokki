# Brazil

Maize (first crop `MZ`, safrinha `MZ2`) and soybean (`SB`). Two regions:

| Region | Scope | Cells | MZ / MZ2 / SB (Mha) | Soils |
|---|---|---|---|---|
| `brazil` | all of Brazil (RDA study area, 2026-11-30) | 44,856 | 5.15 / 12.70 / 37.33 | SoilGrids-for-DSSAT 10 km |
| `brazil-core` | MT PR RS GO MS | 19,678 | 1.41 / 10.94 / 28.39 | same file (see below) |

Both are on MapSPAM 2020 V2r2. Same engine and code as the USA. Brazil differs only in data
and in the two points below. See [docs/conventions.md](../../docs/conventions.md) for crop slots
and seasons that cross 1 January.

> **Read [PROVENANCE.md](PROVENANCE.md) before using Brazilian results.** Management parameters
> come from the literature (`prep/br_agronomy.py`), not from surveys as in the USA. The cultivars
> carry a **preliminary calibration (1차 보정, 2026-12)**: `countries/bra/calibration` over the US one, used with
> `configs/brazil-prelim.yml` (DKB 333B / BRS1030 maize, Northeast low-input maize, soybean
> MG 5-9 LFMAX). Tropical soybean is structurally limited because the generic `M GROUP`
> cultivars have no long-juvenile trait. See docs/rda-study-area.md.

- **Second-crop maize.** Most Brazilian maize is safrinha, sown after the soybean harvest in the
  same field and year, as crop code `MZ2`. Aggregate by the output's `CropSlot` column. The two
  seasons are simulated independently (no carry-over of soil water, N or residue).
- **Campaigns.** Soybean sown Oct 2020 and the safrinha sown Feb 2021 are labelled 2020 and 2021.
  Pair `MZ2` in year Y with `SB` in year Y−1.

## Rebuilding inputs

```bash
python -m tokki.spam.spam_cells --iso3 BRA --harvested <spam harvested-area dir> --out data/bra/inputs/spam-cells-bra.csv
python -m tokki.units.build_units brazil          # agronomy: prep/agronomy.py -> br_agronomy.py
python -m tokki.soil.extract_sol --prefix BR --out data/bra/inputs/BR.SOL \
    --tables data/bra/inputs/unit-information-brazil.jsonl data/bra/inputs/unit-information-brazil-core.jsonl
python -m tokki.weather.power --iso3 bra --cells data/bra/inputs/spam-cells-bra.csv --start 1995 --end 2025 --set 1995-2025_bra-mzsb
python -m tokki.data_sync manifest bra --weather 1995-2025_bra-mzsb
```

`br_agronomy.py` holds every value and its basis. The five core states have the original,
more careful values; the other 22 UFs (added 2026-11-30) have coarser one-line judgements in
its "national extension" block. MATOPIBA (MA, TO, PI, BA), MG and SP hold real area and are
the entries to refine first.

**Soils changed on 2026-11-30.** `BR.SOL` now comes from the SoilGrids-for-DSSAT 10 km
library for every cell, including the core states, so `brazil-core` results differ from
earlier runs. The previous file (ISRIC SoilGrids v2 1 km via `tokki.soil.build_sol`) is kept
locally in `data/bra/archive/`.

**The old 19,681 vs 19,678 puzzle is explained.** `tokki.units.build_units brazil-core`
reproduces the stored core table record for record, except three cells that the September build
dropped for having no SoilGrids v2 data (two on Lagoa Mirim, one on the Paraná river; see
PROVENANCE.md). The stored core table is kept as it was.

Boundaries for `tokki.units.assign_region --country BR`: `data/bra/raw/geo/BR_UF_2022.shp`.
