# Adding a country

Worked through for a country with ISO3 `xxx` and ISO2 `XX`.

1. **Skeleton.** `cp -r templates/country countries/xxx`, then replace `XXX`/`XX`/`xxx` in
   `country.yml`, `regions.yml`, `configs/smoke.yml` and `README.md`.
2. **Decide on data publication.** Set `data: {public: true}` in `country.yml` only if every
   input comes from public sources. Otherwise use a private bucket (`data: {bucket: ...}`).
   Partner or survey data stays in `data/xxx/raw/` and is never committed (the repo is public).
3. **Cells.** Extract the MapSPAM cells and crop areas:
   `python -m tokki.spam.spam_cells --iso3 XXX --harvested <dir> --out data/xxx/inputs/spam-cells-xxx.csv`.
4. **Management.** Write `countries/xxx/prep/build_xxx_input.py`. It turns the cells plus
   country agronomy (sowing windows, N rates, density, irrigation) into
   `data/xxx/inputs/unit-information-<region>.jsonl`. `countries/bra/prep/` is the template
   for literature-based agronomy. The table must validate against
   `engine/static/unit-information.schema.json`.
5. **Regions.** Define them in `regions.yml`. Build the cell → ADM1 lookup with
   `tokki.units.assign_region` (add the country's boundary defaults there) or inside your builder.
6. **Soil.** `python -m tokki.soil.build_sol --input <table> --prefix XX --country XXX --out data/xxx/inputs/XX.SOL`.
7. **Weather.** `python -m tokki.weather.power --iso3 xxx --cells <cells> --start ... --end ... --set <name>`.
   Or use Open-Meteo (ERA5 reanalysis, needs `OM_API_KEY` in `.env`): `python -m tokki.weather.openmeteo`
   with the same arguments. Run it with `--dry-run` first to see the API-call cost. See `tokki/weather/README.md`.
   If the season crosses 1 January, the weather must run one year past the last sowing year.
8. **Cultivars.** Stamp per-cell cultivars (`tokki.cultivar.stamp_cultivars --iso3 xxx`), or add
   a country rule if the US rules don't apply (e.g. GDD to first frost in the tropics).
9. **Smoke fixture.** Take 3–5 representative cells: their rows of the table, their soil
   profiles and their `.WTH` files go into `tests/fixtures/xxx/`. Add `xxx` to
   `tests/run_smoke.sh`. Run it, check the output by eye (yields, dates, no `ERROR.OUT`), then
   save it as expected with
   `python3 tests/compare_outputs.py --canon <run>/result/*.csv tests/expected/xxx.csv`.
10. **Production config.** `configs/<region>.yml` with `extends: ../country.yml` and the table
    name. Run with `bin/tokki countries/xxx/configs/<region>.yml`.
11. **Version the data.** `python -m tokki.data_sync manifest xxx --weather <set>`, commit the
    manifest, then `python -m tokki.data_sync push xxx`.
12. **Calibrate.** Put calibrated CULs in `countries/xxx/calibration/` and add that folder
    *after* `countries/usa/calibration` in `paths.calibration`. Record the evidence in
    `PROVENANCE.md`.

If you find yourself editing engine code for one country, stop. Make it a config option that
defaults to current behaviour, and run the smoke tests for every country.
