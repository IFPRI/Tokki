# Tokki — notes for Claude Code sessions

Multi-country gridded DSSAT. Read README.md and docs/conventions.md first.

- **The repo is PUBLIC (github.com/IFPRI/Tokki).** Never commit anything from `data/`, `.env`,
  partner or survey data, internal project documents, or personal details. Bolivian internal
  documents and partner data are Internal Use and stay in `data/bol/{docs,raw,derived}`
  (Bolivian code, configs and generated model inputs are public).
- Paths: Python uses `tokki.paths`; configs use `paths:`. Never write `~/...` or `res/`.
- Run the engine with `bin/tokki <config>`. Exit 2 means DSSAT failures. Check
  `runs/.../.temp/error/`, not just whether a CSV appeared.
- Any engine change: `tests/run_smoke.sh` must pass for every country before committing.
- Engine sources: `App.java` is LF; `ConfigLoader.java`, `TokkiConfig.java` and several others
  are CRLF. Preserve line endings when editing.
- DSSAT `.SOL` is fixed-column. Edit by column position, never free text.
- Cultivar rules exist in both `tokki/cultivar/cultivar_select.py` and `Utility.java`. Keep
  them in step.
- Python env: `.venv/bin/python` (`pip install -e '.[all]'`).
- Data versioning: after rebuilding inputs, `python -m tokki.data_sync manifest <iso3>` and
  commit the manifest. Pushing to Hugging Face publishes data, so ask first.
- US maize/soybean is calibrated (2026-12 updates preliminary: soybean LFMAX x1.15, NASS irrigated
  split, `usa-mzsb-prelim.yml`). Brazil, Argentina, Australia, Ukraine and US wheat have a
  PRELIMINARY calibration (2026-12, `*-prelim.yml` configs, docs/rda-study-area.md): label their
  yields preliminary (1차 보정). Bolivia (US calibration, frozen soybean file) is NOT calibrated.
