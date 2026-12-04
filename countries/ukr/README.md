# Ukraine

Wheat across Ukraine as MapSPAM 2020 V2r2 delineates it (RDA study area, 2026-11-30):
10,319 cells, 6.83 Mha, in one slot `WH`, all modelled as **winter wheat** (spring wheat is a
few percent of the area and is not represented). Sown Sep–Oct (median DOY 263–278 by zone),
harvested in July: the season crosses 1 January, is labelled by sowing year, and the weather
runs one year past the last sowing year (docs/conventions.md).

> **Preliminary calibration (1차 보정, 2026-12):** `countries/ukr/calibration` (IB0488 G1) with actual N, run with
> `configs/ukraine-prelim.yml`; national FAOSTAT target only. Management values are first-pass literature defaults by agro-climatic
> zone (Polissia/west, Forest-Steppe, Steppe), and the cultivar is the stock DSSAT NEWTON
> (IB0488), a US hard red winter wheat, for every oblast. Read the docstring of
> `prep/agronomy.py` first.

The ADM1 units are MapSPAM's own, mapped to ISO 3166-2:UA codes; they include Krym (code 43).
Soils are SoilGrids-for-DSSAT 10 km profiles, all 200 cm deep; rooting depth is 200 cm.

## Rebuilding inputs

```bash
H=<spam2020V2r2_global_harvested_area dir>
python -m tokki.spam.spam_cells --iso3 UKR --crops WH --harvested $H --out data/ukr/inputs/spam-cells-ukr-wh.csv
python -m tokki.units.build_units ukraine
python -m tokki.soil.extract_sol --prefix UA --tables data/ukr/inputs/unit-information-ukraine.jsonl --out data/ukr/inputs/UA.SOL
python -m tokki.weather.power --iso3 ukr --cells data/ukr/inputs/spam-cells-ukr-wh.csv --start 1995 --end 2025 --set 1995-2025_ukr-wh
python -m tokki.data_sync manifest ukr --weather 1995-2025_ukr-wh
```

## Calibration and validation

None yet. Oblast wheat yields from the State Statistics Service are the natural target.
