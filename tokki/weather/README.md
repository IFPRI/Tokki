# tokki.weather: daily weather → DSSAT `.WTH`

This package has three weather sources and one shared core:

| Module | What it does |
|---|---|
| `power.py` | **Gridded NASA POWER generator.** Takes a list of 5-arcmin cells and writes one `{cell5m}.WTH` per cell for any country. |
| `weathernext/` | **WeatherNext 2 pipeline** (formerly `wn2dssat`). Builds a per-site `.WTH` from WeatherNext 2 history and the 15-day forecast (BigQuery), an optional C3S SEAS5 seasonal tier, and NASA POWER SRAD. |
| `openmeteo.py` | **Gridded Open-Meteo generator** (ERA5 / ERA5-Land reanalysis via the Open-Meteo API). Same cell list in, same `{cell5m}.WTH` out as `power.py`; all four variables on one grid. |
| `nasapower.py` | Shared POWER client: endpoints, parameters, **the two native grids**, HTTP retries, and the point-API helpers. |
| `wth.py` | Shared `.WTH` helpers: TAV/AMP, the Tokki per-cell writer, a header reader and a data reader. |
| `cells.py` | `cell5m` ↔ coordinates; reads cell lists (`.csv`/`.jsonl` with `cell5m, x, y[, elev]`). |
| `legacy_cache.py` | One-off converter for the index-format caches written by the first US run. |

Folders come from `tokki.paths`, so nothing here hard-codes `~/…`.

---

## The grid gotcha (read this first)

POWER does **not** serve all variables on one grid:

| Variable | POWER parameter | Grid | Grid points |
|---|---|---|---|
| TMAX, TMIN | `T2M_MAX`, `T2M_MIN` | MERRA-2, 0.5° lat × 0.625° lon | multiples of 0.5 / 0.625 |
| RAIN | `PRECTOTCORR` | MERRA-2 | multiples of 0.5 / 0.625 |
| SRAD | `ALLSKY_SFC_SW_DWN` | 1° × 1° | k + 0.5 |

A regional SRAD response therefore uses different coordinates from a TMAX response. If you look SRAD up by the MERRA-2 point, only about one longitude in eight matches. The rest is silently dropped and written as SRAD = -99. That is what `srad_fix.py` had to patch in the first US run.

How the code handles it:

- Every lookup goes through `nasapower.grid_point(var, x, y)`, which picks the grid by variable.
- `PowerGrid` keeps a separate point list, index and value array for each variable.
- Regional tiles are anchored on **each grid's own points**. The 2026 US/Brazil scripts anchored SRAD tiles on MERRA-2 points, so a SRAD point just south of the first MERRA-2 row fell outside every tile. As a result, four south-Texas cells in `data/usa/weather/1995-2025_usa-mzsb` (3323070, 3318749–51) have SRAD = -99 on every day. A test covers this case.

The POINT endpoint (`fetch_weather`, `fetch_srad`) resolves grids internally and is not affected.

---

## 1. NASA POWER, gridded (`python -m tokki.weather.power`)

```bash
# Brazil maize/soy set, 1995-2025. Defaults: cache DATA/bra/cache/power,
# output DATA/bra/weather/1995-2025_bra-mzsb
.venv/bin/python -m tokki.weather.power --iso3 bra \
    --cells data/bra/inputs/unit-information-brazil-core.jsonl \
    --start 1995 --end 2025 --set 1995-2025_bra-mzsb

# A few cells only, from the cache, without touching the network
.venv/bin/python -m tokki.weather.power --iso3 usa --cells data/usa/inputs/new-us-cells.csv \
    --only 2134990,2606013 --start 1995 --end 2025 --offline --out /tmp/wth

# Bolivia smoke cells (a dated range is fine too)
.venv/bin/python -m tokki.weather.power --iso3 bol \
    --cells data/bol/inputs/unit-information-smoke.jsonl \
    --start 2015-01-01 --end 2017-12-31 --set smoke
```

What a run does:

1. **Snap each cell** to its MERRA-2 point (TMAX/TMIN/RAIN) and its 1° point (SRAD).
2. **Read the cache.** Every `*_{year}_{VAR}.npz` in `--cache` (plus any read-only `--cache-also` folders) is indexed **by coordinate**. A cache built for one cell set therefore serves any other set, whatever the tile file names are.
3. **Fetch only what is missing.**
   - Requests go to the REGIONAL endpoint: 10°×10° tiles, one variable-year per request.
   - Request starts are rate-limited (`--rate`, default 2/s) across `--workers` threads (default 3).
   - Each request retries with backoff and honours `Retry-After`. A circuit breaker ends a pass after 40 consecutive failures (sustained HTTP 429).
   - Up to `--passes` passes run, `--pass-wait` seconds apart. This replaces `run_regional.sh`, `fill_missing.py` and `finish_weather.sh`.
   - Finished past years are cached as `{lat0}_{lon0}_{year}_{VAR}.npz` (`vals`, `lat`, `lon`) with **every** point returned. The current year is fetched up to yesterday and is never cached.
4. **If data are still missing**, the run writes nothing and exits with code **2**. The cache is kept, so re-running the same command resumes. `--allow-missing` writes the gaps as -99.0 instead.
5. **Write `{cell5m}.WTH`** atomically (Tokki format: `$WEATHER` header, columns `DATE SRAD TMAX TMIN RAIN`, TAV/AMP computed over the whole record).

Header options:

- `--insi` sets the station code. The default depends on the country: `USAW`, `BRAZ`, `BOLI`, otherwise ISO3 + `W`.
- ELEV comes from an `elev` column in the cell list if there is one, otherwise -99.
- `--header-from DIR` copies INSI and ELEV from existing `{cell5m}.WTH` files. The first US run did this to keep its station codes and elevations.
  - Note: the ELEV values of the 3,766 US cells added in 2026 were later copied from each cell's `donor_cell5m` (the soil donor). That step is not part of this generator.
  - ELEV matters for ET through atmospheric pressure. Brazil's headers still say -99; filling them from a DEM needs no refetch.

Gaps: POWER itself has occasional missing days, for example SRAD on 1998-322 at some US points (about 1,900 US cells have one or a few such days). These are written as -99.0 by default, which matches the existing files. `--fill-gaps N` linearly interpolates interior gaps up to N days long.

Library use: `power.generate(cells_df, start, end, out_dir, cache_dir, ...)`, or `PowerGrid` directly.

### Old index-format caches (`legacy_cache.py`)

`data/usa/cache/regional_cache/` and `srad_cache/` come from the first US run. They store row **indices** into that run's point list instead of coordinates. `power.py` skips them with a notice. To use them, decode them once against the original 47,707-cell set:

```bash
.venv/bin/python -m tokki.weather.legacy_cache \
    --regional data/usa/cache/regional_cache --srad data/usa/cache/srad_cache \
    --cells-from-wth data/usa/weather/1995-2025_usa-mzsb \
    --exclude data/usa/inputs/new-us-cells.csv \
    --expect 1677,623 --dst data/usa/cache/power_legacy
.venv/bin/python -m tokki.weather.power --iso3 usa ... --cache-also data/usa/cache/power_legacy
```

- `--expect` checks that the reconstructed set gives the 1,677 MERRA-2 and 623 SRAD points the original run logged.
- `regional_cache/*_SRAD.npz` are skipped, because they were indexed on the wrong grid. SRAD comes from `srad_cache`.

### What `power.py` replaces

| Old script | Now |
|---|---|
| `tokki-results/hindcast/gen_weather.py`, `gen_weather_full.py` (point API, one call per cell) | `power.py` (regional tiles). Point helpers are kept in `nasapower.fetch_weather` |
| `hindcast/gen_weather_regional.py` | `power.py` (coordinate cache instead of indices, two grids) |
| `hindcast/fill_missing.py`, `run_regional.sh`, `finish_weather.sh` | built-in passes, resume and exit code 2 |
| `hindcast/srad_fix.py` | two-grid SRAD built in. Old caches: `legacy_cache.py` |
| `us-weather/gen_weather_us_new.py`, `brazil-weather/gen_weather_bra.py` | `power.py --iso3 usa` or `--iso3 bra` (these were identical except for paths and INSI) |
| `hindcast/stage_hindcast.py` | not carried over. It staged a 400-cell 2010-14 belt test into the old Tokki layout and is not weather generation |
| weather part of `bolivia-enso/prep/smoke_inputs.py` | `power.py --iso3 bol` (see the format note below) |

---

## 2. WeatherNext 2 (`wn2dssat`)

This builds DSSAT `.WTH` daily weather files from Google DeepMind **WeatherNext 2** (0.25° global) via **BigQuery**. For each site it combines three sources into one continuous, gap-free record in the modern DSSAT format (`YYYYDDD` dates):

- the historical archive (shortest-lead nowcast, back to 2022);
- the latest 15-day forecast;
- optionally, an **ECMWF SEAS5 seasonal tier** (C3S) that extends months ahead.

```
history (WeatherNext nowcast) ─┐
WeatherNext 15-day forecast    ├─► daily TMAX/TMIN/RAIN/WIND ─► +SRAD ─► splice ─► .WTH
C3S SEAS5 seasonal (optional) ─┘        (aggregate.py)                   (splice) (wthwrite)
   (fetch.py / c3s.py)                   SRAD: NASA POWER (past) · estimate (near) · C3S (seasonal)
```

```bash
cp tokki/weather/weathernext/config.example.yaml my-sites.yaml   # edit sites/dates
wn2dssat --check-auth                 # BigQuery smoke test
wn2dssat --config my-sites.yaml       # one <WSTA><YY>01.WTH per site in run.output_dir
# same as: .venv/bin/python -m tokki.weather.weathernext --config my-sites.yaml
```

**BigQuery and CDS calls cost money or quota.** Offline tests never make them.

### Credentials and config

Keep secrets out of git.

- `auth.get_client` loads `REPO/.env` (gitignored) and then any `.env` in or above the working directory.
- Set `GOOGLE_APPLICATION_CREDENTIALS` (service-account JSON) or use `gcloud auth application-default login`.
- Set `GOOGLE_CLOUD_PROJECT=<your-gcp-project>` there if `bigquery.project` in the YAML is `null`, which is the example's default.
- A plain API key does **not** authenticate BigQuery.
- The C3S tier needs `~/.cdsapirc` and a one-time licence acceptance for `seasonal-original-single-levels`.
- Keep personal site configs out of the repo.

### Source caveats

- **No solar radiation in WeatherNext 2.** SRAD comes from observed NASA POWER (`ALLSKY_SFC_SW_DWN`, point endpoint via the shared `nasapower.py`) where POWER covers the days. POWER lags about 4–7 days and has no future data, so the recent tail and the forecast window fall back to a Hargreaves or Bristow-Campbell estimate (FAO-56 Ra). The seasonal tier takes SRAD from C3S. The CLI reports the split, e.g. `SRAD: N POWER/M est/K C3S`.
- **No humidity**, so DEWP/RHUM are not written. **No elevation**: set `elev` per site, otherwise it is -99.
- **History is the 6-h-lead nowcast**, not a reanalysis. There is no lead-0 analysis.
- **6-hourly sampling under-resolves the diurnal cycle.** Daily TMAX is biased low and TMIN high compared with an hourly record.
- **TAV/AMP** are computed from the available span, so they are approximate for short seasons.
- **The seasonal tier is the weakest link.**
  - It is about 1°, a deterministic ensemble mean (which damps variability and extremes) and probabilistic by nature. Skill lies in seasonal means and terciles, not in daily sequences.
  - For seasonal risk, an ensemble of member realizations (one `.WTH` per member) is the right approach. It is not built yet.
  - It needs two CDS retrievals per site (6-hourly instantaneous fields and 24-hourly accumulations), which add roughly 20–60 min.

### Cost

- Point queries prune on the `init_time` partition and the `geography` cluster.
- BigQuery's pre-scan *estimate* (about 15 GB/day) ignores clustering, so each query gets an auto-sized `maximum_bytes_billed` backstop.
- Measured billing after pruning was about 0.15 GB/day: a 15-day pull is about 2 GB, a full season 15–20 GB.
- `bigquery.max_gb_billed` aborts any query whose estimate is over budget. `run.include_wind: false` roughly halves the bytes.
- Use the **mean** table. The 50-member table costs about 40× more per point.

### Setting up access (once per account)

1. Request access through the [WeatherNext Data Request form](https://developers.google.com/weathernext).
2. Run `gcloud auth login`, `gcloud auth application-default login` and `gcloud auth application-default set-quota-project <your-gcp-project>`.
3. Enable billing and the BigQuery and Analytics Hub APIs on the project.
4. Subscribe to the **WeatherNext 2 Mean Forecasts** Analytics Hub listing. Put the linked dataset/table names in your config (`weathernext_mean.weathernext_2_0_0_mean` in the example).

### Layout

```
weathernext/
  config.py     load + validate YAML / sites        auth.py     BigQuery client (ADC, .env)
  fetch.py      cost-capped nested-table queries     aggregate.py 6-hourly -> daily
  srad.py       FAO-56 Ra + Hargreaves / B-C         nasapower.py POWER SRAD override (shared client)
  c3s.py        C3S SEAS5 seasonal tier              splice.py   gap-free history+forecast(+seasonal)
  wthwrite.py   site .WTH (WIND col, <WSTA><YY>01)   pipeline.py orchestration; __main__.py CLI
  config.example.yaml
```

It replaces `~/Claude/weathernext-data/wn2dssat` (imports change from `wn2dssat.X` to `tokki.weather.weathernext.X`). The two writers stay separate on purpose: sites use a different header, an extra WIND column and different file names from Tokki cells. They share `compute_tav_amp` and the POWER client.

## 3. Open-Meteo, gridded (`python -m tokki.weather.openmeteo`)

```bash
# Check the cost first (nothing is fetched)
.venv/bin/python -m tokki.weather.openmeteo --iso3 bol \
    --cells data/bol/inputs/unit-information-smoke.jsonl --start 2015 --end 2017 --dry-run
# Fetch and write data/bol/weather/2015-2017_bol-om
.venv/bin/python -m tokki.weather.openmeteo --iso3 bol \
    --cells data/bol/inputs/unit-information-smoke.jsonl --start 2015 --end 2017
```

- **What you get:** daily `temperature_2m_max/min`, `precipitation_sum` and
  `shortwave_radiation_sum` (MJ/m²), aggregated by local day (`timezone=auto`), written in the
  same Tokki `.WTH` layout as `power.py`. Unlike POWER, SRAD is on the same grid as the other
  variables, so the two-grid problem does not arise.
- **Models (`--model`):**
  - `era5_seamless` (default): ERA5-Land (0.1°) where Open-Meteo has the variable, ERA5 (0.25°)
    otherwise. In practice that means temperature from ERA5-Land and rain/radiation from ERA5.
  - `era5`: ERA5 for everything.
  - `era5_land`: Open-Meteo returns **no rain or radiation** for it (checked 2026-11-30), so
    on its own it cannot make a complete file.
- **Elevation:** Open-Meteo corrects temperature to the elevation of the requested point (its
  90 m DEM) and returns that elevation. The generator writes it into the header `ELEV`.
- **API key:** `OM_API_KEY` in the repo `.env` (gitignored) selects the customer endpoint.
  Without it the free endpoint is used, which has a low daily limit and is for non-commercial
  use only. The key is never printed, logged or cached.
- **Cost:** Open-Meteo charges `days/14 × variables/10` calls per location, with a minimum of 1.
  The live `X-RateLimit-Cost` header confirms it: **about 323 calls per cell for 31 years**. The
  run prints an estimate and refuses to start above `--budget` (default 200,000).
  - At 5 M calls a month, the full sets need: Bolivia smoke ≈ 300; Brazil core (19,678 cells)
    ≈ 6.4 M; US CONUS (46,867 cells) ≈ 15 M. So the large sets take several months of quota at
    cell centres.
  - `--model era5 --snap 0.25` requests each 0.25° node once (about 9 cells per node), cutting
    the cost roughly ninefold. The price is that cells sharing a node get identical weather,
    with no per-cell elevation correction.
- **Cache and resume:** `data/<iso3>/cache/openmeteo/<model>/<lat>_<lon>.npz` stores every
  completed past year per location. Extending a range fetches only the new years. The archive
  lags about 5 days, so a year is cached only once its 31 December has arrived complete. If data
  are missing the run writes nothing and exits 2 (`--allow-missing` writes -99.0 instead), the
  same contract as `power.py`.
- **Provenance:** each output folder gets a `_source.json` (model, variables, dates, time).
  Open-Meteo data are CC BY 4.0; ERA5 is from the Copernicus Climate Change Service. Cite both
  when publishing.

### Smoke-cell comparison with NASA POWER (2026-11-30)

`data/<iso3>/weather/smoke-om` (era5_seamless) against the POWER fixtures in
`tests/fixtures/<iso3>/weather`, same days:

| | SRAD bias / r | TMAX bias / r | TMIN bias / r | Rain mm/yr POWER → OM | monthly-rain r |
|---|---|---|---|---|---|
| USA (6 cells, ND/MN, 1995–2025) | 0.0 / 0.95 | −0.7 to −1.3 / 0.99 | +0.4 to +1.5 / 0.99 | 565–643 → 614–718 | 0.91 |
| Brazil (5 cells, 1995–2025) | −0.4 to +0.1 / 0.64–0.93 | −1.8 to +0.1 / 0.74–0.95 | +0.2 to +1.8 / 0.83–0.97 | 1211–1666 → 1237–2012 | 0.81–0.94 |
| Bolivia (3 cells, Santa Cruz, 2015–17) | −0.4 to 0.0 / 0.86 | **−2.7 to −3.2** / 0.84 | −0.5 to −0.2 / 0.90 | **983–1070 → 1340–1705** | **0.48–0.58** |

DSSAT ran cleanly on all four smoke configs with this weather (exit 0, no errors). Mean yields
were similar in the USA and Brazil. In Bolivia they diverged: for maize sown in 2015, POWER
gives 3.9–5.7 t/ha and Open-Meteo 8.7–9.2 t/ha, because Open-Meteo has about twice the
in-season rain. 2015–16 was a strong El Niño, so for ENSO work the choice of source matters.
These are two reanalyses that disagree, and with no station data neither can be called
correct. The Bolivian yields are uncalibrated in any case.

---

## Tests

```bash
.venv/bin/python -m pytest tests/weather -q    # offline: no POWER, BigQuery or CDS calls
```

`test_power_offline.py` covers grid snapping, SRAD tile anchoring, the coordinate cache, date slicing, gap filling, the writer layout, an end-to-end offline run and legacy decoding. `test_weathernext_offline.py` is the former wn2dssat suite. `test_openmeteo_offline.py` uses a fake client to cover the cost formula, snapping, the cache and resume, archive-lag handling and the budget guard.

## Format note: Bolivia smoke files

`data/bol/weather/smoke/*.WTH` were written by `smoke_inputs.py` in a slightly different layout:

- space-separated `%5.1f` columns;
- ELEV fixed at 350;
- `AMP` computed as mean(TMAX) − mean(TMIN), i.e. the diurnal range. DSSAT's AMP is half the range of monthly mean temperatures, which `wth.compute_tav_amp` uses.

`power.py` gives the same daily values. Up to 0.1 differences occur on about 4% of values because Tokki stores POWER values as float32, so values at .x5 can round the other way. The US and Brazil sets were produced the same way.
