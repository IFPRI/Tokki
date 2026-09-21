# Tokki

## Prerequisites

- **Java 25** (or compatible JRE)

This repository includes the **Maven Wrapper** (`./mvnw`), which downloads **Apache Maven 3.9.10** on first use. Prefer that over a system `mvn` install: older Maven releases (for example 3.6.x from `apt`) ship libraries that trigger JDK 24+ warnings about deprecated `sun.misc.Unsafe` and related APIs when you run `mvn package`.

If you use a global Maven install instead, use **3.9.10 or newer** (3.9.12+ once available is ideal for further Guice fixes).

Verify Java:

```bash
java -version
./mvnw -version
```

## Compile DSSAT

```bash
sudo apt install gfortran
sudo apt install maven
sudo apt install cmake
mkdir codebase
cd codebase
git clone https://github.com/dssat/dssat-csm-os
cd dssat-csm-os
mkdir release
cd release
cmake -DCMAKE_BUILD_TYPE=RELEASE ..
make
```

## Preparation

Clone this project

```bash
cd ~/codebase
git clone https://github.com/jawoo/Tokki
cd Tokki
```

Copy DSSAT files to the resource directory

```bash
cd ~/codebase/Tokki/res
cp ~/codebase/dssat-csm-os/Data/* ./.csm
cp ~/codebase/dssat-csm-os/Data/BatchFiles/* ./.csm
cp ~/codebase/dssat-csm-os/Data/Default/* ./.csm
cp ~/codebase/dssat-csm-os/Data/Genotype/* ./.csm
cp ~/codebase/dssat-csm-os/Data/Pest/* ./.csm
cp ~/codebase/dssat-csm-os/Data/StandardData/* ./.csm
cp ~/codebase/dssat-csm-os/release/bin/dscsm048 ./.csm/DSCSM048.EXE

# The Genotype copy above overwrites the calibrated maize/soybean cultivar
# files tracked in this repo with stock DSSAT ones — restore the calibrated ones:
git checkout -- .csm/SBGRO048.CUL .csm/MZCER048.CUL
```

The two `.CUL` files above (`MZCER048.CUL`, `SBGRO048.CUL`) carry this project's calibration and are tracked in the repo; every other file in `res/.csm/` is stock DSSAT, copied in by the commands above. Re-run that final `git checkout` any time a fresh DSSAT copy overwrites them.

The working directories (`res/result` and the `res/.temp` subdirectories) are created automatically on the first run, so no manual setup is needed here. The program also validates its prerequisites (DSSAT binary, weather directory, input files) at startup and exits with a clear message if any are missing.

## Modelled regions

Tokki runs one region at a time, selected entirely through `config.yml`. A region
is a country plus a list of states, named in `prep/regions.py`:

| Region | `config.yml.*` | Cells | Scope |
|---|---|---|---|
| `cornbelt` | `config.yml.cornbelt` | 14,954 | Core US Corn Belt: IA IL IN OH MO NE MN. 63.5% of US maize and 58.6% of US soybean area. **This is the default `config.yml`.** |
| — | `config.yml.conus` | 46,871 | The full CONUS run. Kept for national-scale validation. |
| `brazil-core` | `config.yml.brazil-core` | 19,678 | Brazil's five largest maize/soybean states: MT PR RS GO MS. |

Three keys carry the region: `tableNameUnitInformation` (which input table),
`soilFileName` (which `.SOL`), and `directory.weather` (which weather set). The
soil file's base name **must** match the two-character prefix of every
`soilProfileId` in the table, because the thread writers derive the per-thread
copy's filename from that prefix.

To cut a new US region, add it to `prep/regions.py` and run:

```bash
python3 prep/subset_region.py cornbelt   # -> res/input/unit-information-cornbelt.jsonl
```

Subsetting is cell-wise and lossless, and weather is one file per cell, so a
smaller region just reads fewer of the same `.WTH` files — nothing is regenerated.
The cell-to-state lookup it reads, `res/input/cell-region.csv`, is tracked; rebuild
it with `prep/assign_region.py` (needs geopandas) only when the cell set changes.

## Brazil

Brazil is modelled with the same code as the US, differing only in data and in
two things that are genuinely different about the place.

**Second-crop maize.** Most Brazilian maize is *safrinha*, sown after the soybean
harvest in the same field and the same year. A crop record may therefore carry a
season digit — `MZ2` is second-crop maize — which keys the planting-date scan,
days-to-flowering and the area join separately from the main season. DSSAT never
sees the digit: `Utility.dssatCropCode()` strips it before the CUL filename and
the fixed-column SNX `CR`/`ID_FIELD` fields. Because the DSSAT summary's `CR`
column then reads `MZ` for both seasons, the merged output carries an extra
**`CropSlot`** column that distinguishes them. Aggregate Brazilian maize by
`CropSlot`, not `CropCode`.

The two seasons are simulated independently, so soil water, nitrogen and residue
are **not** carried from the soybean crop into the safrinha that follows it.

**Southern-hemisphere seasons.** A season is labelled by its sowing year, and the
weather must extend one full year beyond the last sowing year or the final
soybean season has nothing to mature into. Soybean sown October 2020 and the
safrinha sown February 2021 are one agricultural campaign but are labelled 2020
and 2021 — downstream aggregation has to pair `MZ2` in year Y with `SB` in Y−1.

Building the Brazilian inputs from scratch:

```bash
python3 prep/spam_cells.py --iso3 BRA --harvested <spam_dir> --out res/input/spam-cells-bra.csv
python3 prep/build_brazil_input.py --region brazil-core
python3 prep/build_sol.py --input res/input/unit-information-brazil-core.jsonl \
    --prefix BR --country BRA --out res/input/BR.SOL     # needs rasterio
```

> **Read `res/input/PROVENANCE-brazil.md` before using Brazilian results.** Both
> regions are now on MapSPAM 2020 V2r2, but Brazil's management parameters are
> literature-derived rather than survey-derived as in the US, and the cultivars
> still carry the US calibration — first-crop maize runs high and tropical soybean
> runs low, the latter structurally, because the generic `M GROUP` cultivars have
> no long-juvenile trait. The plumbing is verified; the yield levels are not yet
> calibrated for Brazil.

## Selecting cultivars

For maize and soybean, Tokki assigns a single **climate-matched cultivar to each grid cell** rather than running one variety everywhere. The choice is recorded explicitly in each crop record of `unit-information.jsonl`, so the input file documents exactly what was simulated where:

```json
{ "code": "MZ", "plantingDate": 120, ..., "cultivar": { "code": "990001", "name": "LONG SEASON" } }
```

The assignment uses each crop's physiological driver:

- **Maize — growing-season GDD (thermal time).** Corn is day-neutral, so relative maturity tracks accumulated heat, which varies with longitude and elevation as well as latitude. Each cell's climatological growing-season GDD (base 10 °C, 30 °C cap, planting → first fall frost, 1995–2025 mean) is stored in `res/input/cell-gdd.csv`; thresholds map it to a LONG / MEDIUM / SHORT season cultivar.
- **Soybean — maturity-group (MG) zones by latitude.** Soybean flowering is photoperiod-driven, so MG tracks latitude. Cells are assigned to published MG-zone band centres, `MG = (46 − latitude) / 2` (clamped to 0–8).

These `cultivar` fields are written by the input generator (see [Input data](#input-data)). If a crop record has no `cultivar` field, the model falls back to a latitude-matched maturity cultivar for maize/soybean, computed at run time — so older input files still run.

**Other crops, or running an explicit set.** For crops other than maize and soybean — or to force a specific set of cultivars — flag them in the cultivar file (`*.CUL`) by adding a space and an asterisk at the end of the line:

```
990002 MEDIUM SEASON        . IB0001 200.0 0.300 800.0 700.0  8.50 38.90 *
```

You can flag as many cultivars as you like; the model runs the cross-product of all flagged cultivars for those crops. (For maize and soybean the per-cell assignment above takes precedence, so flagging is not required.)

## Weather data files

One `.WTH` file per grid cell, named `{cell5m}.WTH`, under `res/weather/<set>/`
where `<set>` is `directory.weather` in `config.yml`.

- **USA** (`1995-2025_usa-mzsb`, 51,473 files for 46,871 modelled cells — a superset, see `res/input/PROVENANCE-usa.md`) — download from [here](https://huggingface.co/buckets/feedcomposer/tokki) and extract the subfolder into `res/weather/`. The Corn Belt run reads a subset of these same files, so it needs nothing extra.
- **Brazil** (`1995-2025_bra-mzsb`, 19,678 cells) — generated from NASA POWER by `~/Claude/brazil-weather/gen_weather_bra.py`.

Both are NASA POWER daily. Note POWER serves these variables on **two** grids:
TMAX/TMIN/RAIN on the 0.5×0.625° MERRA-2 grid and SRAD on a 1° grid. Indexing
SRAD against the MERRA-2 grid silently drops most of it, so a generator has to
carry both grids.

## Input data

The model reads three files from `res/input/` (all tracked in the repository, so a fresh clone runs as-is):

- `unit-information.jsonl` — one JSON object per grid cell, each with a nested list of crops (planting date, fertilizer rates, water supply, planting density, and an optional per-cell `cultivar`; see [Selecting cultivars](#selecting-cultivars)). The base name is set by `tableNameUnitInformation` in `config.yml`.
- `US.SOL` / `BR.SOL` — DSSAT soil profiles, referenced from each cell by `soilProfileId`. Which file is read is set by `soilFileName` in `config.yml`; its base name must match the two-character `soilProfileId` prefix.
- `CO2048.csv` — annual atmospheric CO₂ history (1958–2050, global; shared by every region).

`unit-information.jsonl` was re-based onto MapSPAM 2020 V2r2 in September 2026 — see `res/input/PROVENANCE-usa.md` for what changed and how newly-included cells were filled. It is validated against `res/input/unit-information.schema.json`. The generator also stamps each maize/soybean crop with its climate-matched `cultivar` (maize from `res/input/cell-gdd.csv`, soybean from its latitude MG zone). Regenerate them whenever the source data changes:

```bash
python3 prep/csv_to_jsonl.py   # source CSV -> unit-information.jsonl + US.SOL (schema-validated, cultivars stamped)
python3 prep/export_gis.py     # flatten to a per-crop GIS view for visual QC (res/input/qc/)
```

To (re)assign cultivars on an existing `unit-information.jsonl` without regenerating from the source CSV — for example after re-tuning maturity zones — run the stamper in place:

```bash
python3 prep/stamp_cultivars.py res/input/unit-information.jsonl   # maize by GDD, soybean by MG zone
```

`res/input/cell-gdd.csv` (the per-cell growing-season GDD used for maize assignment) is derived from the weather data; if you regenerate the weather, recompute it before re-stamping. The assignment rules live in `prep/cultivar_select.py`, mirrored by the model's run-time latitude fallback in `Utility.java` — keep the two in step if you change a rule.

See `prep/constructing_unit-information.md` for the provenance of every data column.

## Compile the project

```bash
cd ~/codebase/Tokki
./mvnw clean compile
```

Create the JAR (including dependencies):

```bash
./mvnw clean package
```

This produces:

- `target/tokki-1.0-SNAPSHOT.jar` — project classes only
- `target/tokki-1.0-SNAPSHOT-jar-with-dependencies.jar` — executable JAR including all dependencies

## Execution

Run the executable JAR

```bash
java -jar target/tokki-1.0-SNAPSHOT-jar-with-dependencies.jar
```

## Note

- After all the batch runs are completed, you can pick up the merged CSV output file at ~/codebase/Tokki/res/result directory.
- The values of model input parameters are defined in the "config.yml" file in the root directory.
