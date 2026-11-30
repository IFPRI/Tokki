# Data tree

`data/` (or `$TOKKI_DATA`) is not in git. Generated inputs and weather are versioned on the
Hugging Face bucket `CGIAR/tokki-data` (public; moved from `feedcomposer/tokki` on 2026-11-30) via `tokki.data_sync`. Each country's
`data-manifest.json` (tracked) pins the exact files a commit expects.

```
data/
  dssat/                  stock DSSAT 4.8 data files + DSCSM048.EXE (never edit; overlay instead)
  global/                 cross-country sources (symlinks to shared copies):
    mapspam2020_v2r2/  mapspam-2020-work/  soilgrids-dssat/  weathernext/
  docs/                   presentations and internal write-ups (not public)
  <iso3>/
    inputs/               generated model inputs: unit-information*.jsonl, XX.SOL, cell-*.csv
    weather/<set>/        one {cell5m}.WTH per cell
    raw/                  downloaded or received source data (boundaries, statistics, partner files)
    cache/                re-creatable download caches and logs
    docs/                 internal project documents (e.g. bol/)
    calibration-archive/  earlier CUL snapshots (usa/)
runs/                     run folders (runs/<iso3>/<run-id>/), legacy outputs in runs/usa/legacy/
```

What may be published:

| Country | Inputs and weather | raw/, docs/ |
|---|---|---|
| usa, bra | public bucket (`data: {public: true}`) | never synced |
| bol | public bucket (`data: {public: true}`) | never synced: internal docs and partner data stay local |
| arg, ukr | decide when the data sources are known | never synced |

Commands:

```bash
python -m tokki.data_sync status usa --verify    # local files vs manifest
python -m tokki.data_sync pull bra --weather 1995-2025_bra-mzsb
python -m tokki.data_sync manifest usa           # after rebuilding inputs; commit the result
python -m tokki.data_sync push usa --dry-run
```
