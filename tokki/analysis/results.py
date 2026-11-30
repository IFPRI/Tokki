"""Load and QC a Tokki engine result (``tokki_combinedOutput_*.csv``).

A result row is one simulated season: one cell x crop slot x year. The cell id is
the digits of ``SoilProfileID`` (e.g. ``US02977521`` -> 2977521), which is the
global 5-arcmin ``cell5m`` index: 4320 columns x 2160 rows, row-major from the
north-west corner, 0-based. ``cell_lonlat`` turns it into the cell-centre lon/lat.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

RES_DEG = 5.0 / 60.0
NCOL = 4320

# Columns the standard analysis needs. HWAH = harvested yield, kg/ha dry matter.
BASE_COLS = ["SoilProfileID", "CropCode", "WYEAR", "HWAH", "Area_ha"]
OPTIONAL_COLS = ["CropSlot"]


def cell_lonlat(cell) -> tuple[np.ndarray, np.ndarray]:
    """Cell-centre (lon, lat) of 5-arcmin cell ids."""
    c = np.asarray(cell, dtype="int64")
    lon = -180.0 + (c % NCOL + 0.5) * RES_DEG
    lat = 90.0 - (c // NCOL + 0.5) * RES_DEG
    return lon, lat


def find_result_csv(path) -> Path:
    """Accept a run folder, its ``result/`` folder, or a CSV, and return the CSV.

    A run folder holds ``result/tokki_combinedOutput_*.csv``; the newest one wins.
    A flat folder holding the CSV directly (as in ``runs/usa/legacy``) also works.
    """
    p = Path(path).expanduser().resolve()
    if p.is_file():
        return p
    for d in (p / "result", p):
        hits = sorted(d.glob("tokki_combinedOutput_*.csv"), key=lambda f: f.stat().st_mtime)
        if hits:
            return hits[-1]
    raise FileNotFoundError(f"no tokki_combinedOutput_*.csv under {p}")


def default_analysis_dir(path) -> Path:
    """``<run-folder>/analysis`` for a run folder or a CSV inside it."""
    csv = find_result_csv(path)
    run = csv.parent.parent if csv.parent.name == "result" else csv.parent
    return run / "analysis"


def load_result(path, extra_cols=(), crops=None) -> tuple[pd.DataFrame, dict]:
    """Read only the columns needed, coerce types, drop unusable rows.

    Returns (df, qc). ``df`` has the requested columns plus ``cell`` (int),
    ``lon``/``lat`` (cell centre) and ``CropSlot`` (= CropCode when the result
    predates crop slots). Rows are dropped when HWAH is missing or <= 0 (failed
    simulation), Area_ha is missing or <= 0, WYEAR is missing, or the cell id
    cannot be parsed. ``qc`` counts what was dropped and why.
    """
    csv = find_result_csv(path)
    header = pd.read_csv(csv, nrows=0).columns.str.strip().tolist()
    want = BASE_COLS + [c for c in OPTIONAL_COLS if c in header] + \
        [c for c in extra_cols if c not in BASE_COLS]
    missing = [c for c in BASE_COLS if c not in header]
    if missing:
        raise ValueError(f"{csv.name} lacks columns {missing}")
    df = pd.read_csv(csv, usecols=want, dtype=str)
    for c in df.columns:
        df[c] = df[c].str.strip()
    for c in ["HWAH", "Area_ha", "WYEAR"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["cell"] = pd.to_numeric(df["SoilProfileID"].str.extract(r"(\d+)$")[0], errors="coerce")
    if "CropSlot" not in df:
        df["CropSlot"] = df["CropCode"]
    if crops is not None:
        df = df[df["CropCode"].isin(crops)]

    qc = {"source": csv.name, "rows_total": int(len(df))}
    failed = df["HWAH"].isna() | (df["HWAH"] <= 0)
    qc["failed_sim_by_slot"] = df.loc[failed].groupby("CropSlot").size().astype(int).to_dict()
    bad = {
        "dropped_failed_yield": failed,
        "dropped_bad_area": df["Area_ha"].isna() | (df["Area_ha"] <= 0),
        "dropped_bad_year": df["WYEAR"].isna(),
        "dropped_bad_cell": df["cell"].isna(),
    }
    for k, m in bad.items():
        qc[k] = int(m.sum())
    keep = ~np.logical_or.reduce(list(bad.values()))
    df = df.loc[keep].copy()
    df["WYEAR"] = df["WYEAR"].astype(int)
    df["cell"] = df["cell"].astype("int64")
    df["lon"], df["lat"] = cell_lonlat(df["cell"])

    qc["rows_kept"] = int(len(df))
    qc["cells"] = int(df["cell"].nunique())
    qc["years"] = [int(df["WYEAR"].min()), int(df["WYEAR"].max())] if len(df) else []
    qc["rows_by_slot"] = df.groupby("CropSlot").size().astype(int).to_dict()
    qc["hwah_p05_p50_p95_by_slot"] = {
        s: [round(float(q), 1) for q in g["HWAH"].quantile([0.05, 0.5, 0.95])]
        for s, g in df.groupby("CropSlot")
    }
    return df, qc


def add_campaign(df: pd.DataFrame, shift: dict[str, int] | None = None,
                 slot_col: str = "CropSlot") -> pd.DataFrame:
    """Add a ``campaign`` column: WYEAR plus a per-slot offset.

    Hook for southern-hemisphere double cropping. In Brazil, soybean sown in
    Oct-Nov of year Y and the safrinha maize sown after it in Feb Y+1 are one
    campaign but are labelled Y and Y+1, so ``shift={"MZ2": -1}`` labels both
    with Y (the soybean's sowing year). Aggregating by ``campaign`` instead of
    ``WYEAR`` then pairs them. Default: no shift (campaign == WYEAR).
    """
    off = df[slot_col].map(shift or {}).fillna(0).astype(int)
    return df.assign(campaign=df["WYEAR"] + off)
