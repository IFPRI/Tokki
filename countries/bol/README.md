# Bolivia

Status: the end-to-end smoke test passes (3 Santa Cruz cells, soya verano + maíz, real NASA
POWER weather, **placeholder soils** cloned from US profiles). Production inputs (soils, unit
table, weather for the hindcast) are not built yet. The cultivars carry the US calibration, and
maize is far too high for Bolivia, so it is the first recalibration target.

- `configs/smoke.yml`: the smoke test (`tests/run_smoke.sh bol`).
- `configs/hindcast.yml`: sowing years 1983–2024 (needs weather through 2025).
- Seasons cross 1 January: [docs/conventions.md](../../docs/conventions.md). Keep median
  sowing dates for late-sown crops (sorghum, beans) at or below DOY 335.

Code, configs, the smoke fixture and generated model inputs/weather are public. Internal
project documents and partner data are **Internal Use** and live only in `data/bol/docs/`,
`data/bol/raw/` and `data/bol/derived/`: never commit them, and `tokki.data_sync` never syncs
those folders.

`prep/smoke_inputs.py` rebuilds the smoke inputs in `data/bol/` (`tests/fixtures/bol/` is a
copy). Regenerate the smoke weather with `python -m tokki.weather.power --iso3 bol --cells
data/bol/inputs/unit-information-smoke.jsonl --start 2015-01-01 --end 2017-12-31 --set smoke`.
