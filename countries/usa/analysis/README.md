# US results analysis: Tokki vs USDA NASS

Compares simulated maize and soybean yields with NASS county and state survey yields.
The shared steps (loading, aggregation, metrics, figures) live in `tokki/analysis/`.
This folder adds the US-specific parts: the county boundaries, NASS, and the report.

## Run

```bash
.venv/bin/python countries/usa/analysis/analyze_run.py runs/usa/<run-id>
# or a CSV:      ... analyze_run.py runs/usa/legacy/tokki_combinedOutput_1785718679890.csv --out <dir>
# options:       --out DIR  --nass-dir DIR  --no-fetch  --no-figures  --no-report
```

Output goes to `<run-folder>/analysis/` by default:

| File | Content |
|---|---|
| `qc.json` | rows read and dropped (failed sims HWAH ≤ 0, bad area/year/cell), failures per crop slot, cells matched to counties, pair counts |
| `sim_county.parquet`, `sim_state.parquet` | area-weighted simulated yield per county or state × crop × year, for every simulated year |
| `county_comparison.csv/.parquet`, `state_comparison.csv/.parquet` | sim vs NASS for each pair: `sim_kg_ha_dry, obs_kg_ha_dry, area_ha, n_pixels` |
| `metrics_summary.csv` | n, obs/sim mean, bias (sim−obs), MAE, RMSE, RRMSE %, r, R², slope, intercept per level × crop × year, plus `ALL` |
| `figs/` | `scatter_county.png`, `timeseries_national.png`, `bias_map_county.png` |
| `report.html` | self-contained summary page (figures inlined) |

Method: cell centres are joined to the 2024 Census cartographic counties
(`DATA/usa/raw/geo/cb_2024_us_county_500k.shp`). HWAH is area-weighted by
`Area_ha`. Crop slots of one crop (MZ, MZ2) are pooled, because NASS reports one
corn yield. NASS bu/acre at market moisture is converted to kg/ha dry matter
(corn 25.4012 kg/bu at 15.5%, soybean 27.2155 kg/bu at 13.0%). Pooled metrics are
unweighted across county-years. The console also prints the area-weighted bias.

## NASS data

`nass.py` reads the cache in `--nass-dir`, which defaults to `DATA/usa/cache/nass/`
and holds `nass_county.parquet` and `nass_state.parquet`. If crop-years are
missing, it fetches them from QuickStats and adds them to the cache, unless you pass
`--no-fetch`. The request is SURVEY, annual (`reference_period_desc=YEAR`),
`domain_desc=TOTAL`, all production practices. Withheld values and "other
(combined)" counties are dropped. The API key comes from `$NASS_API_KEY` or from
`NASS_API_KEY=` in the repo's `.env` (gitignored). Never put it in a committed file.

The 2021–2025 pull from the legacy work is cached at
`runs/usa/legacy/analysis/out/` (legacy schema, read as is). Seed the default cache with
`cp runs/usa/legacy/analysis/out/nass_*.parquet data/usa/cache/nass/`, or point
`--nass-dir` at that folder.

## Files

| File | Role |
|---|---|
| `analyze_run.py` | entry point; runs the old step1→step6 pipeline in one pass |
| `nass.py` | QuickStats fetch, cache, and unit conversion |
| `report.py` | `report.html` builder (also standalone: `report.py <analysis-dir>`) |
| `archive/` | one-off scripts from the 2026 calibration work; see `archive/README.md` |

## Migration from `tokki-results/analysis/scripts`

| Old | New |
|---|---|
| `step1_qc.py` | `tokki.analysis.results.load_result` |
| `step2_county_join.py` | `tokki.analysis.aggregate.assign_cells` + `analyze_run.counties` |
| `step3_aggregate.py` | `tokki.analysis.aggregate.area_weighted` |
| `step4_nass.py` | `nass.py` (fetch and cache logic merged with `level_analysis_national.py`'s per-year retrying pull) |
| `step5_compare.py` | `analyze_run.py` + `tokki.analysis.metrics` |
| `step6_figures.py` | `tokki.analysis.figures` |
| `analyze_run.py` | `analyze_run.py` (now also writes figures, `qc.json` and the report) |
| `build_report.py` | `report.py` (data-driven, without the v1-specific narrative); original in `archive/` |
| `maps/make_maps.py` | `tokki/analysis/maps.py` |
| `build_report_final.py`, `build_monitoring.py`, `compare_runs.py`, `diag_v3/4/5.py`, `draft_calibration.py`, `level_analysis_national.py` | `archive/` (paths fixed only) |

Changes from the old pipeline, all deliberate:
- Cell coordinates are the exact cell centre from the cell id. The old code used the
  CSV's LAT/LONG (2 dp) or the jsonl's x/y (3–4 dp). About 25 of 47,707 border cells
  now fall in a different county.
- `n_pixels` counts distinct cells, as `level_analysis_national.py` did. Old
  `analyze_run.py` counted rows. The two are the same unless a cell has two slots of
  one crop.
- `metrics_summary.csv` now always includes `r` and `intercept`, and begins with
  `level, CropCode, WYEAR`.
