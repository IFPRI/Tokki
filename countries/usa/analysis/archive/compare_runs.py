#!/usr/bin/env python3
"""Old (v1) vs new (v2) metrics delta + v2 figures (scatter, bias maps)."""
import os
import numpy as np, pandas as pd
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import geopandas as gpd
from tokki import paths  # migrated: paths via tokki.paths

BASE = str(paths.runs("usa") / "legacy" / "analysis")
v1 = pd.read_csv(f"{BASE}/out/metrics_summary.csv")
v2 = pd.read_csv(f"{BASE}/out_v2/metrics_summary.csv")

def pooled(df, level="county"):
    d = df[(df.level==level)&(df.WYEAR.astype(str)=="ALL")].set_index("CropCode")
    return d
p1, p2 = pooled(v1), pooled(v2)

print("================ OLD (single cultivar) vs NEW (latitude MG/RM) — county pooled ================")
hdr = f"{'crop':4} | {'metric':9} | {'OLD':>10} | {'NEW':>10} | {'change':>12}"
for crop,name in [("MZ","Corn"),("SB","Soybean")]:
    print(f"\n-- {name} --")
    for k,lab,fmt in [("sim_mean","sim kg/ha","{:,.0f}"),("bias_ME","bias","{:+,.0f}"),
                      ("RRMSE_pct","RRMSE %","{:.0f}"),("R2","R2","{:.2f}"),("slope","slope","{:.2f}")]:
        a,b = p1.loc[crop,k], p2.loc[crop,k]
        print(f"  {lab:10}: {fmt.format(a):>10}  ->  {fmt.format(b):>10}")

# soybean spatial-flip check: per-year slope old vs new
print("\n== Soybean county slope by year (negative = wrong spatial pattern) ==")
for yr in [2021,2022,2023,2024,2025]:
    s1 = v1[(v1.level=='county')&(v1.CropCode=='SB')&(v1.WYEAR.astype(str)==str(yr))].slope.iloc[0]
    s2 = v2[(v2.level=='county')&(v2.CropCode=='SB')&(v2.WYEAR.astype(str)==str(yr))].slope.iloc[0]
    print(f"  {yr}: old {s1:+.2f}  ->  new {s2:+.2f}")

# ---- v2 figures ----
OUT=f"{BASE}/out_v2"; FIG=f"{OUT}/figs"; os.makedirs(FIG,exist_ok=True)
cty=pd.read_parquet(f"{OUT}/county_comparison.parquet"); cty["diff_kg_ha"]=cty.sim_kg_ha_dry-cty.obs_kg_ha_dry
CROPS={"MZ":"Corn","SB":"Soybean"}; YEARS=sorted(cty.WYEAR.unique())
CY=plt.cm.viridis(np.linspace(0,0.9,len(YEARS)))

fig,axes=plt.subplots(1,2,figsize=(12,5.6))
for ax,(code,name) in zip(axes,CROPS.items()):
    d=cty[cty.CropCode==code]
    for c,yr in zip(CY,YEARS):
        dy=d[d.WYEAR==yr]; ax.scatter(dy.obs_kg_ha_dry,dy.sim_kg_ha_dry,s=6,color=c,alpha=.35,label=str(yr))
    hi=max(d.obs_kg_ha_dry.max(),d.sim_kg_ha_dry.max())*1.02
    ax.plot([0,hi],[0,hi],"k--",lw=1,label="1:1"); ax.set_xlim(0,hi); ax.set_ylim(0,hi)
    ax.set_xlabel("NASS observed (kg/ha dry)"); ax.set_ylabel("Tokki simulated (kg/ha dry)")
    ax.set_title(f"{name} — NEW (latitude MG/RM), {len(d)} pairs"); ax.legend(fontsize=7,ncol=2,loc="upper left")
fig.tight_layout(); fig.savefig(f"{FIG}/scatter_county.png",dpi=110); plt.close(fig)

shp=gpd.read_file(str(paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp"))[["GEOID","STATEFP","geometry"]]
conus=shp[~shp.STATEFP.isin(["02","15","60","66","69","72","78"])].to_crs("EPSG:5070")
fig,axes=plt.subplots(1,2,figsize=(14,5.4))
for ax,(code,name) in zip(axes,CROPS.items()):
    d=cty[cty.CropCode==code].groupby("FIPS")["diff_kg_ha"].mean().reset_index()
    g=conus.merge(d,left_on="GEOID",right_on="FIPS",how="left")
    g.plot(ax=ax,column="diff_kg_ha",cmap="RdBu",vmin=-4000,vmax=4000,legend=True,
           missing_kwds={"color":"#eeeeee"},legend_kwds={"label":"sim - obs (kg/ha dry)","shrink":.6})
    conus.boundary.plot(ax=ax,color="#999",lw=.1); ax.set_title(f"{name} — NEW mean bias by county"); ax.axis("off")
fig.tight_layout(); fig.savefig(f"{FIG}/bias_map_county.png",dpi=120); plt.close(fig)
print(f"\nv2 figures -> {FIG}")
