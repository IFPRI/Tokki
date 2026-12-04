# Australia

Wheat across Australia (RDA study area, 2026-11-30): 5,689 cells on MapSPAM 2020 V2r2,
10.95 Mha, in one slot `WH`: spring wheat sown on the autumn break (median DOY 135–150 by
state) and harvested Oct–Dec of the same year. The season does not cross 1 January.

> **Preliminary calibration (1차 보정, 2026-12):** `countries/aus/calibration` (AW0071 G1/P5/G2) with actual N, run with
> `configs/australia-prelim.yml`; national FAOSTAT target only. Management values are first-pass literature defaults (GRDC, ABARES), and
> the cultivar is the stock DSSAT spring wheat Yecora Rojo (AW0071) for every state. The stock
> Australian line, Hartog, was tried first: its vernalisation requirement delayed flowering by
> a whole season in Western Australia (comparison in `prep/agronomy.py`). Read the docstring of `prep/agronomy.py` first.

Known simplifications:
- Soils are SoilGrids-for-DSSAT 10 km profiles, all 200 cm deep; rooting depth is 200 cm.
  Australian subsoil constraints (sodicity, salinity, boron) usually cap effective rooting far
  shallower, so plant-available water is overstated and drought understated.
- One cultivar everywhere; Western and South Australia grow quicker types.

## Rebuilding inputs

```bash
H=<spam2020V2r2_global_harvested_area dir>
python -m tokki.spam.spam_cells --iso3 AUS --crops WH --harvested $H --out data/aus/inputs/spam-cells-aus-wh.csv
python -m tokki.units.build_units australia
python -m tokki.soil.extract_sol --prefix AU --tables data/aus/inputs/unit-information-australia.jsonl --out data/aus/inputs/AU.SOL
python -m tokki.weather.power --iso3 aus --cells data/aus/inputs/spam-cells-aus-wh.csv --start 1995 --end 2025 --set 1995-2025_aus-wh
python -m tokki.data_sync manifest aus --weather 1995-2025_aus-wh
```

## Calibration and validation

None yet. ABARES state wheat yields are the natural target.
