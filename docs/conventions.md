# Conventions and gotchas

Rules that apply to every country. Country READMEs only add what is specific to them.

## Grid cells and identifiers

- A modelling unit is a 5-arcminute grid cell, identified by `cell5m`:
  `row * 4320 + col`, with `col = floor((x + 180) / (5/60))`, `row = floor((90 - y) / (5/60))`.
- Weather files are named `{cell5m}.WTH`, one per cell, in `data/<iso3>/weather/<set>/`.
- `soilProfileId` is a two-letter prefix plus the 8-digit zero-padded `cell5m`
  (`US02139425`, `BR05798972`, `BO05565561`). The schema enforces `^[A-Z]{2}[0-9]{8}$`.
- **The soil file's base name must equal that prefix** (`US.SOL`, `BR.SOL`, `BO.SOL`) and is
  set with `soilFileName` in the country config. The engine's thread writers derive the
  per-thread soil copy's file name from `soilProfileId.substring(0, 2)`. It is set explicitly
  rather than derived from the ISO3 code because the first two letters of an ISO3 code are not
  a reliable ISO2 (`CHL` and `CHN` would both give `CH`).

## Seasons that cross 1 January

This applies to the southern hemisphere (Brazil, Bolivia, Argentina) **and** to northern-
hemisphere winter crops (e.g. Ukrainian winter wheat, sown Sep–Oct, harvested Jul).

- **A season is labelled by its sowing year.** DSSAT starts the run on 1 January of the sowing
  year and bounds harvest in the following year (`HDATE` in `yy+1`, `HARVS = M`). This was
  verified end to end on Bolivian soybean (PDAT 2016-336 → MDAT 2017-076).
- **Weather must extend one full year beyond the last sowing year**, or the final season has
  nothing to mature into. With weather to 2025, the last sowing year is 2024:
  `firstPlantingYear: 1995`, `numberOfYears: 30`.
- **Keep median sowing dates at or below DOY 335.** The rainfall-onset scan searches ±30 days
  around the median and is constrained to the sowing year (the year-wrap fix, PR #9), so a
  window that would run past 31 December is truncated.
- **Campaign pairing is a downstream job.** Brazilian soybean sown Oct 2020 and the safrinha
  maize sown after it in Feb 2021 are one agricultural campaign but are labelled 2020 and 2021.
  To reconstruct a campaign, pair `MZ2` in year Y with `SB` in year Y−1.

## Second crops (crop slots)

A crop record's code may carry a season digit: `MZ2` is second-crop (safrinha) maize. The digit
keys the planting-date scan, days-to-flowering and the area join separately from the main
season. DSSAT never sees it: `Utility.dssatCropCode()` strips it before the CUL filename and
the fixed-column SNX fields. The DSSAT summary's `CR` column then reads `MZ` for both seasons,
so the merged output carries a **`CropSlot`** column. **Aggregate by `CropSlot`, not
`CropCode`.** The two seasons are simulated independently: soil water, N and residue are not
carried from the first crop into the second.

## Cultivars and calibration

- Stock DSSAT lives in `data/dssat/`. Each country's calibrated CULs live in
  `countries/<iso3>/calibration/` and are listed in `paths.calibration` in `country.yml`. At
  run time the engine copies stock DSSAT into the run folder and then each calibration folder
  on top, in order, so later entries win.
- A country without its own calibration lists `countries/usa/calibration` explicitly. That
  makes "this runs on the US calibration" visible in the config, not hidden.
- Maize and soybean cultivars are assigned per cell in the input table (`cultivar` field),
  using `tokki.cultivar` (maize by growing-season GDD from `cell-gdd.csv`, soybean by MG zone
  `MG = (46 − |lat|)/2`). The engine falls back to a latitude rule for records without a
  `cultivar`. **The rule exists in two places**, `tokki/cultivar/cultivar_select.py` and
  `Utility.java`, so change both together.
- The US definition of GDD ("planting → first fall frost") means nothing in the tropics.
  Tropical countries need their own maize assignment rule before stamping.

## Weather

NASA POWER serves TMAX/TMIN/RAIN on the 0.5 × 0.625° MERRA-2 grid and SRAD on a **1° grid**.
Indexing SRAD against the MERRA-2 grid silently drops most of it, so generators must carry both
grids. `tokki.weather` handles this once for every country.

## DSSAT file formats

- **DSSAT's soil reader is fixed-column.** Writing a free-text value into a fixed-width field
  (e.g. an 11-character string in the 5-character `TEXTURE` field) shifts every column after it
  and fails with error 5010 / `IPSOIL`. When cloning or editing profiles, substitute only the
  10-character soil id and keep every other column.
- `App.java` is LF. Several other engine sources (`ConfigLoader.java`, `TokkiConfig.java`, ...)
  are **CRLF**. Edit them in a way that keeps their line endings, or the diff buries the real
  change.

## Failures

The engine runs every DSSAT simulation even if some fail. Each failed run's `ERROR.OUT` is
copied to `runs/<iso3>/<run-id>/.temp/error/F_ERROR_*.OUT`. The run then **exits with code 2**
and prints a warning, and its thread folders are kept for debugging. Never treat a merged
output CSV as success without checking the exit code.

## Runs and provenance

Every run writes `runs/<iso3>/<run-id>/manifest.txt` (git commit, dirty flag, sha256 of every
staged input and calibration file, weather set and file count) and `config.resolved.yml`
(the fully merged config). Quote the run id when reporting results.
