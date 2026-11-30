"""Cell lists: 5-arcmin `cell5m` ids and their centre coordinates.

cell5m = row * 4320 + col on the global 5-arcmin grid, row 0 at 90N, col 0 at 180W.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

RES = 5 / 60
NCOL = 4320


def cell5m(x: float, y: float) -> int:
    """cell5m id of the 5-arcmin cell containing (x=lon, y=lat)."""
    return int((90 - y) / RES) * NCOL + int((x + 180) / RES)


def centre(c5: int) -> tuple[float, float]:
    """(x, y) centre of a cell5m."""
    row, col = divmod(int(c5), NCOL)
    return (-180 + (col + 0.5) * RES, 90 - (row + 0.5) * RES)


def read_cells(path: str | Path, only=None) -> pd.DataFrame:
    """Read a cell list (.csv or .jsonl) with at least cell5m, x, y.

    An optional `elev` column (metres) is carried through for the .WTH header.
    Duplicate cell5m rows (one per crop in some jsonl files) keep the first.
    `only` restricts to an iterable of cell5m ids. Order is preserved.
    """
    path = Path(path)
    if path.suffix == ".jsonl":
        keep = ("cell5m", "x", "y", "elev")
        rows = []
        with path.open() as fh:
            for line in fh:
                if line.strip():
                    r = json.loads(line)
                    rows.append({k: r[k] for k in keep if k in r})
        df = pd.DataFrame(rows)
    else:
        df = pd.read_csv(path)
    missing = {"cell5m", "x", "y"} - set(df.columns)
    if missing:
        raise ValueError(f"{path}: missing column(s) {sorted(missing)}")
    cols = ["cell5m", "x", "y"] + (["elev"] if "elev" in df.columns else [])
    df = df[cols].drop_duplicates("cell5m").reset_index(drop=True)
    df["cell5m"] = df["cell5m"].astype(int)
    if only is not None:
        only = {int(c) for c in only}
        df = df[df["cell5m"].isin(only)].reset_index(drop=True)
    return df


def cells_from_wth_dir(directory: str | Path, exclude=()) -> pd.DataFrame:
    """Cell list from the {cell5m}.WTH names in a folder, coordinates from cell5m."""
    ex = {int(c) for c in exclude}
    ids = sorted(int(p.stem) for p in Path(directory).glob("*.WTH")
                 if p.stem.isdigit() and int(p.stem) not in ex)
    xy = [centre(c) for c in ids]
    return pd.DataFrame({"cell5m": ids, "x": [a for a, _ in xy], "y": [b for _, b in xy]})
