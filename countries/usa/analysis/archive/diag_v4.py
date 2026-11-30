#!/usr/bin/env python3
"""3-way run comparison (v1/v2/v3) + soybean/maize bias by latitude band."""
import os
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import geopandas as gpd
from tokki import paths  # migrated: paths via tokki.paths

BASE = str(paths.runs("usa") / "legacy" / "analysis")
runs = {"v1 (single cult.)":"out","v2 (zone, generic)":"out_v2","v3 (calibrated)":"out_v4","v4 (LFMAX 0.6)":"out_v4"}

print("================ 3-WAY county-pooled comparison ================")
for crop,name in [("MZ","Corn"),("SB","Soybean")]:
    print(f"\n-- {name} --   (obs mean ~ {'8,578' if crop=='MZ' else '2,798'} kg/ha dry)")
    print(f"  {'run':22} {'sim':>7} {'bias':>8} {'bias%':>6} {'RRMSE%':>7} {'R2':>5} {'slope':>6}")
    for label,d in runs.items():
        m = pd.read_csv(f"{BASE}/{d}/metrics_summary.csv")
        r = m[(m.level=='county')&(m.CropCode==crop)&(m.WYEAR.astype(str)=='ALL')].iloc[0]
        print(f"  {label:22} {r.sim_mean:7,.0f} {r.bias_ME:+8,.0f} {r.bias_ME/r.obs_mean*100:+5.0f}% {r.RRMSE_pct:6.0f}% {r.R2:5.2f} {r.slope:6.2f}")

# latitude-band bias, v3
print("\n================ v3 bias by latitude band (county pairs) ================")
for crop,name in [("MZ","Corn"),("SB","Soybean")]:
    c = pd.read_parquet(f"{BASE}/out_v4/county_comparison.parquet")
    c = c[c.CropCode==crop].copy()
    # county centroid latitude via shapefile
    if 'LATc' not in c:
        shp = gpd.read_file(str(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp"))[["GEOID","geometry"]].to_crs(4326)
        shp["LATc"] = shp.geometry.centroid.y
        c = c.merge(shp[["GEOID","LATc"]], left_on="FIPS", right_on="GEOID", how="left")
    c["band"] = pd.cut(c.LATc, [24,34,38,41,44,50], labels=["<34","34-38","38-41","41-44",">44"])
    g = c.groupby("band", observed=True).apply(
        lambda d: pd.Series({"n":len(d),"obs":d.obs_kg_ha_dry.mean(),"sim":d.sim_kg_ha_dry.mean(),
                             "bias%":(d.sim_kg_ha_dry-d.obs_kg_ha_dry).mean()/d.obs_kg_ha_dry.mean()*100}),
        include_groups=False)
    print(f"\n-- {name} --")
    print(g.round({"n":0,"obs":0,"sim":0,"bias%":0}).to_string())

# ---- v3 figures ----
OUT=f"{BASE}/out_v4"; FIG=f"{OUT}/figs"; os.makedirs(FIG,exist_ok=True)
cty=pd.read_parquet(f"{OUT}/county_comparison.parquet"); cty["diff_kg_ha"]=cty.sim_kg_ha_dry-cty.obs_kg_ha_dry
CROPS={"MZ":"Corn","SB":"Soybean"}; YEARS=sorted(cty.WYEAR.unique()); CY=plt.cm.viridis(np.linspace(0,.9,len(YEARS)))
fig,axes=plt.subplots(1,2,figsize=(12,5.6))
for ax,(code,nm) in zip(axes,CROPS.items()):
    d=cty[cty.CropCode==code]
    for c,yr in zip(CY,YEARS):
        dy=d[d.WYEAR==yr]; ax.scatter(dy.obs_kg_ha_dry,dy.sim_kg_ha_dry,s=6,color=c,alpha=.35,label=str(yr))
    hi=max(d.obs_kg_ha_dry.max(),d.sim_kg_ha_dry.max())*1.02
    ax.plot([0,hi],[0,hi],"k--",lw=1,label="1:1"); ax.set_xlim(0,hi); ax.set_ylim(0,hi)
    ax.set_xlabel("NASS observed (kg/ha dry)"); ax.set_ylabel("Tokki simulated (kg/ha dry)")
    ax.set_title(f"{nm} — v3 (calibrated), {len(d)} pairs"); ax.legend(fontsize=7,ncol=2,loc="upper left")
fig.tight_layout(); fig.savefig(f"{FIG}/scatter_county.png",dpi=110); plt.close(fig)
shp=gpd.read_file(str(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp"))[["GEOID","STATEFP","geometry"]]
conus=shp[~shp.STATEFP.isin(["02","15","60","66","69","72","78"])].to_crs("EPSG:5070")
fig,axes=plt.subplots(1,2,figsize=(14,5.4))
for ax,(code,nm) in zip(axes,CROPS.items()):
    d=cty[cty.CropCode==code].groupby("FIPS")["diff_kg_ha"].mean().reset_index()
    g=conus.merge(d,left_on="GEOID",right_on="FIPS",how="left")
    g.plot(ax=ax,column="diff_kg_ha",cmap="RdBu",vmin=-4000,vmax=4000,legend=True,
           missing_kwds={"color":"#eee"},legend_kwds={"label":"sim - obs (kg/ha dry)","shrink":.6})
    conus.boundary.plot(ax=ax,color="#999",lw=.1); ax.set_title(f"{nm} — v3 mean bias by county"); ax.axis("off")
fig.tight_layout(); fig.savefig(f"{FIG}/bias_map_county.png",dpi=120); plt.close(fig)
print(f"\nv3 figures -> {FIG}")
