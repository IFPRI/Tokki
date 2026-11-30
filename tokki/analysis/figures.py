"""Standard obs-vs-sim figures, from a comparison table with columns
<crop_col>, <year_col>, sim_kg_ha_dry, obs_kg_ha_dry, area_ha (+ an admin id for maps)."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

SIM, OBS = "sim_kg_ha_dry", "obs_kg_ha_dry"
DEFAULT_NAMES = {"MZ": "Maize", "MZ2": "Maize (2nd crop)", "SB": "Soybean"}


def _names(cmp, crop_col, names):
    names = {**DEFAULT_NAMES, **(names or {})}
    return {c: names.get(c, c) for c in sorted(cmp[crop_col].unique())}


def scatter(cmp: pd.DataFrame, out: Path, obs_label="Observed", level="county",
            crop_col="CropCode", year_col="WYEAR", names=None) -> Path:
    """Sim vs obs, one panel per crop, coloured by year, with a 1:1 line."""
    crops = _names(cmp, crop_col, names)
    years = sorted(cmp[year_col].unique())
    colors = plt.cm.viridis(np.linspace(0, 0.9, len(years)))
    fig, axes = plt.subplots(1, len(crops), figsize=(6 * len(crops), 5.6), squeeze=False)
    for ax, (code, name) in zip(axes[0], crops.items()):
        d = cmp[cmp[crop_col] == code]
        for c, yr in zip(colors, years):
            dy = d[d[year_col] == yr]
            ax.scatter(dy[OBS], dy[SIM], s=6, color=c, alpha=0.35, label=str(yr))
        hi = max(d[OBS].max(), d[SIM].max()) * 1.02
        ax.plot([0, hi], [0, hi], "k--", lw=1, label="1:1")
        ax.set_xlim(0, hi); ax.set_ylim(0, hi)
        ax.set_xlabel(f"{obs_label} (kg/ha, dry)"); ax.set_ylabel("Tokki simulated (kg/ha, dry)")
        ax.set_title(f"{name} — {level}-level ({len(d)} pairs)")
        ax.legend(fontsize=7, markerscale=1.5, loc="upper left", ncol=2 if len(years) <= 10 else 4)
    fig.tight_layout(); fig.savefig(out, dpi=110); plt.close(fig)
    return out


def timeseries(cmp: pd.DataFrame, out: Path, obs_label="Observed", scope="national",
               crop_col="CropCode", year_col="WYEAR", names=None) -> Path:
    """Area-weighted sim and obs per year over the matched footprint."""
    crops = _names(cmp, crop_col, names)
    fig, axes = plt.subplots(1, len(crops), figsize=(6 * len(crops), 4.8), squeeze=False)
    for ax, (code, name) in zip(axes[0], crops.items()):
        d = cmp[cmp[crop_col] == code]
        ts = d.groupby(year_col).apply(
            lambda g: pd.Series({"sim": np.average(g[SIM], weights=g["area_ha"]),
                                 "obs": np.average(g[OBS], weights=g["area_ha"])}),
            include_groups=False)
        ax.plot(ts.index, ts.obs, "-o", color="#1b7837", label=obs_label)
        ax.plot(ts.index, ts.sim, "-s", color="#762a83", label="Tokki simulated")
        ax.set_title(f"{name} — {scope} area-weighted"); ax.set_xlabel("Year")
        ax.set_ylabel("Yield (kg/ha, dry)")
        if len(ts) <= 12:
            ax.set_xticks(ts.index)
        ax.set_ylim(0, ts.max().max() * 1.2); ax.legend(fontsize=8); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(out, dpi=110); plt.close(fig)
    return out


def bias_map(cmp: pd.DataFrame, admin, admin_id: str, out: Path, cmp_id: str | None = None,
             vlim: float = 4000, crop_col="CropCode", year_col="WYEAR", level="county",
             names=None) -> Path:
    """Choropleth of mean (sim - obs) per admin unit, pooled over years.

    ``admin`` is a GeoDataFrame already clipped/projected for display;
    ``admin_id`` is its key column and ``cmp_id`` the matching column in ``cmp``.
    """
    cmp_id = cmp_id or admin_id
    crops = _names(cmp, crop_col, names)
    yrs = sorted(cmp[year_col].unique())
    span = f"{yrs[0]}-{yrs[-1]}" if len(yrs) > 1 else str(yrs[0])
    fig, axes = plt.subplots(1, len(crops), figsize=(7 * len(crops), 5.4), squeeze=False)
    for ax, (code, name) in zip(axes[0], crops.items()):
        d = (cmp[cmp[crop_col] == code].assign(diff=lambda x: x[SIM] - x[OBS])
             .groupby(cmp_id)["diff"].mean().rename("diff_kg_ha").reset_index())
        g = admin.merge(d, left_on=admin_id, right_on=cmp_id, how="left")
        g.plot(ax=ax, column="diff_kg_ha", cmap="RdBu", vmin=-vlim, vmax=vlim,
               edgecolor="none", legend=True, missing_kwds={"color": "#eeeeee"},
               legend_kwds={"label": "sim - obs (kg/ha dry)", "shrink": 0.6})
        admin.boundary.plot(ax=ax, color="#999999", lw=0.1)
        ax.set_title(f"{name} — mean bias by {level} ({span})"); ax.axis("off")
    fig.tight_layout(); fig.savefig(out, dpi=120); plt.close(fig)
    return out
