# Archive: one-off US analysis scripts (Jul–Aug 2026)

These scripts were written during the 2021–2025 US calibration work (runs v1→v7) and
the first national 1995–2025 run. They are kept for provenance. Only their paths were
changed: they now use `tokki.paths` and point at `runs/usa/legacy/analysis/`. Each
change is marked `# migrated`. Most of them read or write fixed `out*` folders and
contain hard-coded numbers, so they reproduce the legacy outputs. They are not
general tools. For new runs, use `../analyze_run.py`.

The `out*` folders under `runs/usa/legacy/analysis/`:
`out` = v1, single cultivar everywhere. `out_v2` = latitude maturity zones with
generic cultivars. `out_v3` = maize G2/G3 restored. `out_v4` = soybean LFMAX
1.0→0.6. `out_v5` = LFMAX graduated by maturity group, the "final" calibration.
`out_v6`/`out_v7` = later 2021–2025 reruns, produced by the old `analyze_run.py`
only, so they have no figures. `out_national` = the 1995–2025 national run, from
`level_analysis_national.py`. The result CSVs behind v1–v7 no longer exist.

| Script | Purpose | Reads → writes |
|---|---|---|
| `compare_runs.py` | v1 vs v2 county-pooled metric deltas, soybean per-year slope (sign flip) check, v2 scatter and bias-map figures | `out`, `out_v2` → `out_v2/figs` |
| `diag_v3.py` | 3-way table (v1/v2/v3), v3 bias by latitude band (county centroid), v3 figures | `out*` → `out_v3/figs` |
| `diag_v4.py` | Same as diag_v3, with v4 added. As written, both the "v3" and "v4" rows read `out_v4` | → `out_v4/figs` |
| `diag_v5.py` | v1–v5 table and latitude bands on v5. As written, it plots `out_v3` data titled "v5 (final)" into `out_v3/figs` | → `out_v3/figs` |
| `draft_calibration.py` | Draft CULs: keeps each zone cultivar's phenology, copies a donor's yield coefficients (maize DEKALB XL71 IB0009 G2/G3/PHINT; soybean Bragg IB0001 LFMAX…). This produced the drafts now in `DATA/usa/calibration-archive/drafts/`. Its original input was the then-live engine CULs (with zone cultivars); it now points at stock `DATA/dssat`, which may lack those lines | → `runs/usa/legacy/calibration-drafts/` (not the archive, to avoid overwriting) |
| `level_analysis_national.py` | County/state vs NASS for the national 1995–2025 run, with its own NASS pull (1995–2025, retry, per-year county). Produced `out_national` | legacy CSV → `out_national` (default overwrites it; pass an out dir) |
| `build_report.py` | HTML report for v1 (2021–2025): metrics tables plus hard-coded narrative | `out` → `out/report.html` |
| `build_report_final.py` | Replaced report.html with the v1→v5 calibration story. The journey and LFMAX-by-MG tables are hard-coded | `out_v5/figs` → `out/report.html` |
| `build_monitoring.py` | `monitoring.html`: write-up of a high/average/low corn-year classifier (30-year leave-one-out vs NASS). Confusion matrix is hard-coded; image `out_classifier_timeline.png` | → `out/monitoring.html` |

Notes:
- `level_analysis_national.py` gets cell coordinates from `unit-information.jsonl`.
  The original read the V2r0 table (47,707 cells). The current table is V2r2 (46,871
  cells), so a rerun would silently drop about 4,600 legacy cells. `../analyze_run.py`
  computes coordinates from the cell id and has no such dependency.
- `out_classifier_timeline.png`, `out_hindcast_timeseries.png` and `out/scope.html`
  are in `runs/usa/legacy/analysis/`, but no script in the old workspace produced
  them. The classifier and hindcast code was not in `tokki-results/analysis/scripts`.
