# Argentina

Maize and soybean across Argentina (RDA study area, 2026-11-30): 9,519 cells on MapSPAM 2020
V2r2, in four crop slots:

| Slot | Meaning | Area (Mha) |
|---|---|---|
| `MZ` | early-sown maize (maíz temprano), Sep–Oct | 3.10 |
| `MZ2` | late-sown maize (maíz tardío), Dec | 4.58 |
| `SB` | first soybean (soja de primera), Oct–Nov | 11.80 |
| `SB2` | second soybean after wheat (soja de segunda), Dec | 4.75 |

MapSPAM has one maize and one soybean layer, so each is split by provincial shares
(`prep/agronomy.py`). All seasons cross 1 January: labelled by sowing year, weather runs one
year past the last sowing year (docs/conventions.md). Aggregate by the output's `CropSlot`.

> **Preliminary calibration (1차 보정, 2026-12):** `countries/arg/calibration` (maize G3, soybean LFMAX, second-crop "2ND"
> lines), run with `configs/argentina-prelim.yml`. Management values are first-pass literature defaults, not survey means,
> and the cultivars are the generic US-calibrated maize lines and soybean maturity groups. The
> plumbing is tested; yield levels are not. Read the docstring of `prep/agronomy.py` first.

Known simplifications:
- Late maize in the north and second soybean in southern Buenos Aires are sown in late December
  or January; their median sowing dates are capped at DOY 345 so the sowing-date scan stays
  within the year. That biases those slots 1–3 weeks early.
- The late-maize and second-soybean shares are fixed in time. Late maize was minor before ~2010
  and is now over half of maize area, so early hindcast years overstate it.
- Second soybean is simulated on its own, without the preceding wheat's water and N use.
- Soils are SoilGrids-for-DSSAT 10 km profiles, all 200 cm deep; rooting depth is 200 cm.

## Rebuilding inputs

```bash
H=<spam2020V2r2_global_harvested_area dir>
python -m tokki.spam.spam_cells --iso3 ARG --harvested $H --out data/arg/inputs/spam-cells-arg.csv
python -m tokki.units.build_units argentina
python -m tokki.soil.extract_sol --prefix AR --tables data/arg/inputs/unit-information-argentina.jsonl --out data/arg/inputs/AR.SOL
python -m tokki.weather.power --iso3 arg --cells data/arg/inputs/spam-cells-arg.csv --start 1995 --end 2025 --set 1995-2025_arg-mzsb
python -m tokki.data_sync manifest arg --weather 1995-2025_arg-mzsb
```

## Calibration and validation

None yet. Provincial yield statistics (Ministerio de Agricultura, Estimaciones Agrícolas) are
the natural target.
