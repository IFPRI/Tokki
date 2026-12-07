"""Unit tests for tokki.analysis (no data files needed)."""
import numpy as np
import pandas as pd
import geopandas as gpd
from shapely.geometry import box

from tokki.analysis import aggregate, metrics, rda_tercile, results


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


def test_rda_olympic_and_call():
    assert rda_tercile.olympic([5, 1, 3, 2, 4]) == 3.0
    assert rda_tercile.call(-0.5) == 0 and rda_tercile.call(0.43) == 1 and rda_tercile.call(0.44) == 2


def test_rda_classes_by_hand():
    y = pd.Series([10.0, 12, 11, 13, 9, 14], index=range(2000, 2006))
    prev = np.array([10.0, 12, 11, 13, 9])
    z = (14 - 11.0) / prev.std(ddof=1)            # Olympic mean of the five = mean(10, 11, 12) = 11
    c = rda_tercile.classes(y)
    assert list(c.index) == [2005] and c[2005] == rda_tercile.call(z) == 2


def test_rda_trend_adjuster_uses_only_earlier_years():
    obs = pd.Series(100.0 + 2 * np.arange(10), index=range(2000, 2010))
    obs[2009] = 1e6                                 # a later outlier must not change the fit for 2009
    f = rda_tercile.trend_adjuster(obs)(2009)
    assert abs(f(2004) - (100 + 2 * 4) / (100 + 2 * 9)) < 1e-9
    assert rda_tercile.trend_adjuster(obs)(2003) is None   # fewer than 5 earlier years


def test_rda_trend_lifts_flat_model_to_match_trending_obs():
    rng = np.random.default_rng(0)
    yrs = range(1990, 2025)
    noise = rng.normal(0, 1, len(yrs))
    obs = pd.Series(100 + 1.5 * np.arange(len(yrs)) + 4 * noise, index=yrs)
    sim = pd.Series(100 + 4 * noise, index=yrs)      # same weather signal, no technology trend
    raw, trend = rda_tercile.score(sim, obs), rda_tercile.score(sim, obs, trend=True)
    assert trend["hit"] > raw["hit"] and trend["sim_above"] > raw["sim_above"]


def test_rda_classify_forecast():
    hist = pd.Series([10.0, 12, 11, 13, 9], index=range(2021, 2026))
    r = rda_tercile.classify_forecast(hist, [11.0, 14.0, 5.0, 11.5], 2026)
    assert r["olympic_baseline"] == 11 and r["p_normal"] == 0.5 and r["p_above"] == 0.25 and r["p_below"] == 0.25
