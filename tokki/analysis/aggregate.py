"""Cell -> admin-unit assignment and area-weighted aggregation.

Admin boundaries are passed in as a GeoDataFrame, so this works for any country
(US counties, Brazilian municipalities/UFs, ...).
"""
from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd


def assign_cells(df: pd.DataFrame, admin: gpd.GeoDataFrame, cols: list[str],
                 cell_col: str = "cell") -> tuple[pd.DataFrame, dict]:
    """Attach admin attributes ``cols`` to each row of ``df`` by the cell centre.

    Joins each unique cell once (point-in-polygon, ``within``), keeps the first
    match for a point on a shared border, and drops rows whose cell falls in no
    polygon (inner join). ``df`` needs ``cell_col``, ``lon`` and ``lat``.
    Returns (joined df, {"cells", "cells_matched", "rows_before", "rows_after"}).
    """
    cells = df[[cell_col, "lon", "lat"]].drop_duplicates(cell_col)
    pts = gpd.GeoDataFrame(cells[[cell_col]],
                           geometry=gpd.points_from_xy(cells["lon"], cells["lat"]),
                           crs="EPSG:4326")
    poly = admin[cols + ["geometry"]].to_crs("EPSG:4326")
    j = gpd.sjoin(pts, poly, how="inner", predicate="within").drop_duplicates(cell_col)
    lut = j[[cell_col] + cols]
    out = df.merge(lut, on=cell_col, how="inner")
    info = {"cells": int(len(cells)), "cells_matched": int(len(lut)),
            "rows_before": int(len(df)), "rows_after": int(len(out))}
    return out, info


def area_weighted(df: pd.DataFrame, keys: list[str], value: str = "HWAH",
                  weight: str = "Area_ha", out: str = "sim_kg_ha_dry",
                  cell_col: str = "cell") -> pd.DataFrame:
    """sum(value*weight)/sum(weight) per group, plus total weight and cell count.

    Returns ``keys + [out, "area_ha", "n_pixels"]``; ``n_pixels`` counts distinct
    cells (a cell with two slots of the same crop counts once).
    """
    d = df[keys + [value, weight, cell_col]].copy()
    d["_wy"] = d[value] * d[weight]
    g = d.groupby(keys, observed=True, sort=True)
    res = g.agg(_wy=("_wy", "sum"), area_ha=(weight, "sum"),
                n_pixels=(cell_col, "nunique")).reset_index()
    res[out] = np.where(res["area_ha"] > 0, res["_wy"] / res["area_ha"], np.nan)
    res["n_pixels"] = res["n_pixels"].astype(float)
    return res[keys + [out, "area_ha", "n_pixels"]]
