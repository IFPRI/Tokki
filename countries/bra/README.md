# Brazil

Maize (first crop `MZ`, safrinha `MZ2`) and soybean (`SB`) in the five largest producing
states, MT PR RS GO MS: 19,678 cells on MapSPAM 2020 V2r2 (1.41 Mha first-crop maize,
10.94 Mha safrinha, 28.39 Mha soybean). Same engine and code as the USA. Brazil differs only
in data and in the two points below. See [docs/conventions.md](../../docs/conventions.md) for
crop slots and seasons that cross 1 January.

> **Read [PROVENANCE.md](PROVENANCE.md) before using Brazilian results.** Management parameters
> come from the literature (`prep/br_agronomy.py`), not from surveys as in the USA. The cultivars
> still carry the **US calibration** (`country.yml` lists `countries/usa/calibration`).
> First-crop maize runs high. Tropical soybean runs low, structurally, because the generic
> `M GROUP` cultivars have no long-juvenile trait. The plumbing is verified; the yield levels
> are not calibrated.

- **Second-crop maize.** Most Brazilian maize is safrinha, sown after the soybean harvest in the
  same field and year, as crop code `MZ2`. Aggregate by the output's `CropSlot` column. The two
  seasons are simulated independently (no carry-over of soil water, N or residue).
- **Campaigns.** Soybean sown Oct 2020 and the safrinha sown Feb 2021 are labelled 2020 and 2021.
  Pair `MZ2` in year Y with `SB` in year Y−1.

## Rebuilding inputs

```bash
python -m tokki.spam.spam_cells --iso3 BRA --harvested <spam harvested-area dir> --out data/bra/inputs/spam-cells-bra.csv
python countries/bra/prep/build_brazil_input.py --region brazil-core
python -m tokki.soil.build_sol --input data/bra/inputs/unit-information-brazil-core.jsonl \
    --prefix BR --country BRA --out data/bra/inputs/BR.SOL        # needs rasterio + network
python -m tokki.weather.power --iso3 bra --cells data/bra/inputs/unit-information-brazil-core.jsonl --start 1995 --end 2025 --set 1995-2025_bra-mzsb
python -m tokki.data_sync manifest bra --weather 1995-2025_bra-mzsb
```

Known issue (2026-11-30): re-running `build_brazil_input.py` on the current
`spam-cells-bra.csv` gives 19,681 cells, against 19,678 in the stored table. The September
scripts give the same 19,681, so the inputs changed after the table was built. Resolve this
before rebuilding the production table.

Boundaries for `tokki.units.assign_region --country BR`: `data/bra/raw/geo/BR_UF_2022.shp`.
