"""Unit tests for tokki.analysis (no data files needed)."""
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import box

from tokki.analysis import aggregate, metrics, results


def test_cell_lonlat_matches_known_cell():
    # US02977521 -> 32.54 N, 93.21 W in the engine output (2-dp)
    lon, lat = results.cell_lonlat([2977521])
    assert abs(lon[0] - -93.2083333) < 1e-6 and abs(lat[0] - 32.5416667) < 1e-6


def test_area_weighted_and_assign():
    lon, lat = results.cell_lonlat([0, 1, 2])
    df = pd.DataFrame({"cell": [0, 1, 2, 2], "lon": np.r_[lon, lon[2]], "lat": np.r_[lat, lat[2]],
                       "CropCode": "MZ", "WYEAR": 2020,
                       "HWAH": [1000.0, 3000.0, 2000.0, 4000.0], "Area_ha": [1.0, 3.0, 1.0, 1.0]})
    admin = gpd.GeoDataFrame({"id": ["A", "B"]},
                             geometry=[box(-180, 89, lon[1] + 0.01, 90), box(lon[1] + 0.01, 89, -170, 90)],
                             crs="EPSG:4326")
    j, info = aggregate.assign_cells(df, admin, ["id"])
    assert info["cells_matched"] == 3
    out = aggregate.area_weighted(j, ["id", "CropCode", "WYEAR"]).set_index("id")
    assert out.loc["A", "sim_kg_ha_dry"] == (1000 * 1 + 3000 * 3) / 4
    assert out.loc["B", "sim_kg_ha_dry"] == 3000 and out.loc["B", "n_pixels"] == 1


def test_skill_perfect_and_offset():
    o = np.array([1.0, 2.0, 3.0])
    s = metrics.skill(o + 1, o)
    assert s.bias_ME == 1 and s.RMSE == 1 and abs(s.R2 - 1) < 1e-12 and abs(s.slope - 1) < 1e-12


def test_campaign_shift():
    df = pd.DataFrame({"CropSlot": ["SB", "MZ2", "MZ"], "WYEAR": [2020, 2021, 2020]})
    assert results.add_campaign(df, {"MZ2": -1}).campaign.tolist() == [2020, 2020, 2020]
