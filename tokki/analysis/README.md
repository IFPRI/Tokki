# tokki.analysis: country-agnostic results analysis

Building blocks for analysing an engine result
(`runs/<iso3>/<run-id>/result/tokki_combinedOutput_*.csv`). Country code, such as
`countries/usa/analysis/`, supplies the admin boundaries and observed statistics.

| Module | What it does |
|---|---|
| `results.py` | `find_result_csv(run|csv)`, `default_analysis_dir(run)` (`<run>/analysis`), `load_result()` (reads only the needed columns, coerces types, drops failed or invalid rows, returns a QC dict), `cell_lonlat()` (5-arcmin cell id to cell centre), `add_campaign()` |
| `aggregate.py` | `assign_cells(df, admin_gdf, cols)` joins each unique cell centre to a polygon (point in polygon). `area_weighted(df, keys)` returns Σ(HWAH·Area_ha)/Σ(Area_ha), area and distinct-cell count per group |
| `metrics.py` | `skill(sim, obs)`: n, means, bias, MAE, RMSE, RRMSE %, r, R², OLS slope and intercept. `metrics_table()` gives skill per crop × year plus a pooled `ALL` row |
| `figures.py` | Sim-vs-obs scatter, area-weighted time series, and a choropleth of mean bias per admin unit (pass in the boundaries) |
| `maps.py` | Crop-area extent maps from a region's `unit-information*.jsonl`. Presets: `us-cornbelt`, `brazil-core`. `python -m tokki.analysis.maps --out <dir> [region ...]` |

Conventions:
- The cell id is the digits of `SoilProfileID`, which is the global 5-arcmin
  `cell5m` index. Coordinates come from the id, not from the CSV's 2-decimal LAT/LONG.
- Results without a `CropSlot` column get `CropSlot = CropCode`. Aggregate by
  `CropCode` to pool the slots of one crop (for example MZ and MZ2, area-weighted),
  or by `CropSlot` to keep them apart.
- Southern-hemisphere campaigns: soybean sown in year Y and the safrinha maize
  (`MZ2`) sown after it in Y+1 belong to one campaign. Call
  `add_campaign(df, {"MZ2": -1})` and group by `campaign` instead of `WYEAR`.
  Nothing else in the package assumes a year convention.
