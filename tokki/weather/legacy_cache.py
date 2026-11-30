"""Convert pre-2026-09-20 index-format POWER caches to the coordinate format.

The first US regional run (hindcast/gen_weather_regional.py + fill_missing.py +
srad_fix.py) stored each tile as `idx` = row numbers into
sorted(set(grid points of THAT run's cell set)), not coordinates. Those files can
only be decoded with the exact cell set that built them. This tool decodes them
and writes `{lat0}_{lon0}_{year}_{VAR}.npz` files (vals, lat, lon) that
tokki.weather.power reads for any cell set.

Inputs it understands
  regional_cache/{la}_{lo}_{yr}_{TMAX|TMIN|RAIN}.npz   MERRA-2 points (converted)
  regional_cache/{la}_{lo}_{yr}_SRAD.npz               SKIPPED: indexed against the
                                                       MERRA-2 grid (the SRAD bug)
  srad_cache/{la}_{lo}_{yr}.npz                         1-deg SRAD points (converted)

For the US set the original cells are the 47,707 files of the first run, i.e.
data/usa/weather/1995-2025_usa-mzsb minus data/usa/inputs/new-us-cells.csv:

    python -m tokki.weather.legacy_cache \\
        --regional data/usa/cache/regional_cache --srad data/usa/cache/srad_cache \\
        --cells-from-wth data/usa/weather/1995-2025_usa-mzsb \\
        --exclude data/usa/inputs/new-us-cells.csv \\
        --expect 1677,623 --dst data/usa/cache/power_legacy

(The decode is checked: --expect asserts the MERRA-2/SRAD point counts the
original run logged, and every idx must fall inside the point list.)
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import nasapower as npw
from .cells import cells_from_wth_dir, read_cells


def point_lists(cells: pd.DataFrame) -> dict[str, list[tuple[float, float]]]:
    xs, ys = cells["x"].to_numpy(), cells["y"].to_numpy()
    return {
        npw.MERRA2: sorted({npw.merra2_point(x, y) for x, y in zip(xs, ys)}),
        npw.SRAD1: sorted({npw.srad_point(x, y) for x, y in zip(xs, ys)}),
    }


def _convert(src: Path, dst: Path, pts: list, name: str) -> None:
    with np.load(src) as z:
        idx = np.asarray(z["idx"], dtype=np.int64)
        vals = z["vals"]
    if idx.size and idx.max() >= len(pts):
        raise ValueError(f"{src.name}: idx {idx.max()} >= {len(pts)} points - wrong cell set")
    lat = np.array([pts[i][0] for i in idx], dtype=np.float64)
    lon = np.array([pts[i][1] for i in idx], dtype=np.float64)
    np.savez_compressed(dst / name, vals=vals.astype(np.float32), lat=lat, lon=lon)


def convert(cells: pd.DataFrame, dst: Path, regional: Path | None = None,
            srad: Path | None = None, expect: tuple[int, int] | None = None) -> dict:
    pts = point_lists(cells)
    got = (len(pts[npw.MERRA2]), len(pts[npw.SRAD1]))
    if expect and got != tuple(expect):
        raise ValueError(f"cell set gives {got} (MERRA-2, SRAD) points, expected {expect}")
    dst.mkdir(parents=True, exist_ok=True)
    n = {"merra2": 0, "srad": 0, "skipped_bad_srad": 0}
    if regional:
        for f in sorted(regional.glob("*.npz")):
            m = re.fullmatch(r"(-?\d+)_(-?\d+)_(\d{4})_(\w+)\.npz", f.name)
            if not m:
                continue
            if m.group(4) == "SRAD":
                n["skipped_bad_srad"] += 1
                continue
            _convert(f, dst, pts[npw.MERRA2], f.name)
            n["merra2"] += 1
    if srad:
        for f in sorted(srad.glob("*.npz")):
            m = re.fullmatch(r"(-?\d+)_(-?\d+)_(\d{4})\.npz", f.name)
            if m:
                _convert(f, dst, pts[npw.SRAD1], f"{m.group(1)}_{m.group(2)}_{m.group(3)}_SRAD.npz")
                n["srad"] += 1
    return {"points": got, **n}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tokki.weather.legacy_cache", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--regional", type=Path, help="old regional_cache folder")
    ap.add_argument("--srad", type=Path, help="old srad_cache folder")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--cells", type=Path, help="the ORIGINAL cell list (csv/jsonl)")
    g.add_argument("--cells-from-wth", type=Path, help="derive the cell set from {cell5m}.WTH names")
    ap.add_argument("--exclude", type=Path, help="csv/jsonl of cells to drop from --cells-from-wth")
    ap.add_argument("--expect", help="MERRA2,SRAD point counts the original run logged")
    ap.add_argument("--dst", type=Path, required=True, help="output folder (coordinate format)")
    a = ap.parse_args(argv)
    if a.cells:
        cells = read_cells(a.cells)
    else:
        ex = read_cells(a.exclude)["cell5m"] if a.exclude else ()
        cells = cells_from_wth_dir(a.cells_from_wth, exclude=ex)
    expect = tuple(int(v) for v in a.expect.split(",")) if a.expect else None
    res = convert(cells, a.dst, a.regional, a.srad, expect)
    print(f"{len(cells)} cells -> {res}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
