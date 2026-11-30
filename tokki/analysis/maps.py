"""Crop-area extent maps for a modelled region (from tokki-results/maps/make_maps.py).

One figure per region: a panel showing the modelled cell footprint, then one
panel per crop showing harvested area per 5-arcmin cell, read straight from the
region's ``unit-information*.jsonl``.

Encoding note. Area per cell is a magnitude, so it takes a SEQUENTIAL ramp -- one
hue, light to dark. The class breaks and the ramp are identical in every panel and
in every figure, so a colour means the same number of hectares everywhere: panels
are directly comparable to each other and US to Brazil. That only works because
every cell is the same 5-arcmin grid cell; the caveat is that such a cell covers
~8,400 ha at 13 S but only ~6,400 ha at 42 N, so the same hectare count is a
larger share of the cell in the Corn Belt than in Mato Grosso.

Usage:
    python -m tokki.analysis.maps --out <dir> [us-cornbelt brazil-core ...]
"""
from __future__ import annotations

import argparse
import json
import math
import textwrap
from pathlib import Path

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.colors import ListedColormap, BoundaryNorm  # noqa: E402
from matplotlib.patches import Patch  # noqa: E402
import geopandas as gpd  # noqa: E402

from tokki import paths  # noqa: E402

RES = 5.0 / 60.0
NCOL = 4320
KM_PER_INCH = 580.0      # shared map scale across all regional figures

# --- design tokens (dataviz reference palette, light mode) -------------------
SURFACE   = "#fcfcfb"
INK       = "#0b0b0b"
INK_2     = "#52514e"
MUTED     = "#898781"
HAIRLINE  = "#e1e0d9"
BORDER    = "#c3c2b7"
# Sequential blue, steps 100..700 -- light to dark, one hue.
RAMP = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf", "#184f95", "#0d366b"]
SLOT1 = "#2a78d6"                      # categorical slot 1, for the flat extent panel
BREAKS = [25, 100, 250, 500, 1000, 2000, 4000, 1e9]
BIN_LABELS = ["25–100", "100–250", "250–500", "500–1 000",
              "1 000–2 000", "2 000–4 000", "≥ 4 000"]

CMAP = ListedColormap(RAMP)
NORM = BoundaryNorm(BREAKS, CMAP.N)

# ADM1 boundary source per country: (shapefile, ADM1-code column).
# The US has no state file in data/, so states are dissolved from counties.
ADM1 = {
    "usa": (paths.raw("usa") / "geo" / "cb_2024_us_county_500k.shp", "STUSPS"),
    "bra": (paths.raw("bra") / "geo" / "BR_UF_2022.shp", "SIGLA_UF"),
}

REGIONS = {
    "us-cornbelt": dict(
        key="us-cornbelt", iso3="usa",
        jsonl=paths.inputs("usa") / "unit-information-cornbelt.jsonl",
        title="U.S. Corn Belt",
        subtitle="Seven states · 14,954 modelled grid cells · MapSPAM 2020 V2r2",
        crops=[("MZ", "Maize"), ("SB", "Soybean")],
        states=["IA", "IL", "IN", "OH", "MO", "NE", "MN"],
        note=("Source: MapSPAM 2020 V2r2 · Tokki grid. Cells added by the V2r2 update "
              "take their soil profile from the nearest existing cell, so soil in those "
              "cells is a neighbour's, not a fresh observation."),
    ),
    "brazil-core": dict(
        key="brazil-core", iso3="bra",
        jsonl=paths.inputs("bra") / "unit-information-brazil-core.jsonl",
        title="Brazil — core producing states",
        subtitle="Five states · 19,678 modelled grid cells · MapSPAM 2020 V2r2",
        crops=[("MZ", "Maize, first crop"), ("MZ2", "Maize, safrinha"), ("SB", "Soybean")],
        states=["MT", "GO", "MS", "PR", "RS"],
        note=("Source: MapSPAM 2020 · Tokki grid. MapSPAM reports ONE maize area per "
              "cell covering both seasons; the first-crop/safrinha division is a CONAB "
              "state-level share, so within a state the two maize panels differ by a "
              "constant factor, not by observation."),
    ),
}


def load(jsonl):
    """{cell5m: {crop code: area_ha}} from a unit-information JSONL."""
    cells = {}
    for line in open(jsonl):
        line = line.strip()
        if not line:
            continue
        r = json.loads(line)
        cells[r["cell5m"]] = {c["code"]: c["area"] for c in r["crops"]}
    return cells


def boundaries(iso3):
    """ADM1 polygons with a ``code`` column, EPSG:4326."""
    shp, col = ADM1[iso3]
    g = gpd.read_file(shp)[[col, "geometry"]]
    if iso3 == "usa":
        g = g[g[col].notna()].dissolve(by=col).reset_index()
    return g.rename(columns={col: "code"}).to_crs("EPSG:4326")


def grid_for(cells, code, rmin, rmax, cmin, cmax):
    a = np.full((rmax - rmin + 1, cmax - cmin + 1), np.nan)
    for c5, crops in cells.items():
        v = crops.get(code)
        if v is None:
            continue
        a[c5 // NCOL - rmin, c5 % NCOL - cmin] = v
    return a


def draw(spec: dict, out_dir) -> Path:
    """Draw one regional figure; ``spec`` as in REGIONS (``jsonl``, ``iso3``, ``title``,
    ``subtitle``, ``crops``, ``states``, ``note``, ``key``)."""
    cells = load(spec["jsonl"])
    rows = [c // NCOL for c in cells]
    cols = [c % NCOL for c in cells]
    rmin, rmax, cmin, cmax = min(rows), max(rows), min(cols), max(cols)
    west  = -180 + cmin * RES
    east  = -180 + (cmax + 1) * RES
    north = 90 - rmin * RES
    south = 90 - (rmax + 1) * RES
    extent = [west, east, south, north]
    pad = 0.6
    x0, x1 = west - pad, east + pad
    y0, y1 = south - pad, north + pad
    aspect = 1.0 / math.cos(math.radians((north + south) / 2))

    bnd = boundaries(spec["iso3"])
    inreg = bnd[bnd["code"].isin(spec["states"])]

    panels = [("__extent__", "Modelled extent")] + spec["crops"]
    n = len(panels)

    # --- explicit layout, in inches, so nothing collides -----------------
    # Panel width is derived from a FIXED map scale shared by both regional
    # figures, so the Corn Belt and Brazil can be compared for physical extent
    # and not just for colour. Fixing degrees-per-inch would not do it: a degree
    # of longitude is 111.32*cos(lat) km, so the same degree span is a different
    # distance at 43 N than at 21 S.
    km_wide = (x1 - x0) * 111.32 * math.cos(math.radians((north + south) / 2))
    PW = km_wide / KM_PER_INCH                   # panel width
    GAP = 0.18
    PH = PW * ((y1 - y0) / (x1 - x0)) * aspect   # panel height from padded spans
    L, R = 0.30, 0.30
    HEADER, LABELS = 1.00, 0.52                  # title block, per-panel labels
    LEGEND, FOOTER = 0.62, 0.52
    fig_w = L + n * PW + (n - 1) * GAP + R
    fig_h = HEADER + LABELS + PH + LEGEND + FOOTER
    fig = plt.figure(figsize=(fig_w, fig_h), facecolor=SURFACE)

    map_bottom = (LEGEND + FOOTER) / fig_h
    map_h = PH / fig_h

    for i, (code, label) in enumerate(panels):
        ax = fig.add_axes([(L + i * (PW + GAP)) / fig_w, map_bottom,
                           PW / fig_w, map_h])
        ax.set_facecolor(SURFACE)
        bnd.boundary.plot(ax=ax, linewidth=0.4, edgecolor=HAIRLINE, zorder=1)

        if code == "__extent__":
            a = np.full((rmax - rmin + 1, cmax - cmin + 1), np.nan)
            for c5 in cells:
                a[c5 // NCOL - rmin, c5 % NCOL - cmin] = 1.0
            ax.imshow(a, extent=extent, origin="upper", aspect=aspect,
                      cmap=ListedColormap([SLOT1]), vmin=0, vmax=1,
                      interpolation="nearest", zorder=2)
            note = f"{len(cells):,} cells"
        else:
            a = grid_for(cells, code, rmin, rmax, cmin, cmax)
            ax.imshow(a, extent=extent, origin="upper", aspect=aspect,
                      cmap=CMAP, norm=NORM, interpolation="nearest", zorder=2)
            note = f"{np.nansum(a)/1e6:.2f} Mha · {int(np.isfinite(a).sum()):,} cells"

        inreg.boundary.plot(ax=ax, linewidth=0.7, edgecolor=BORDER, zorder=3)
        ax.set_xlim(x0, x1); ax.set_ylim(y0, y1)

        if i == 0:                                # one scale bar per figure
            km = 400.0
            deg = km / (111.32 * math.cos(math.radians((north + south) / 2)))
            bx, by = x0 + 0.04 * (x1 - x0), y0 + 0.035 * (y1 - y0)
            ax.plot([bx, bx + deg], [by, by], color=INK_2, lw=1.6,
                    solid_capstyle="butt", zorder=5)
            ax.text(bx + deg / 2, by + 0.018 * (y1 - y0), f"{km:.0f} km",
                    fontsize=7.5, color=INK_2, ha="center", va="bottom", zorder=5)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.set_xticks([]); ax.set_yticks([])
        ax.set_xlabel(""); ax.set_ylabel("")   # newer geopandas labels axes from the CRS

        # Panel label and its key number, stacked above the map in figure
        # coordinates so they can never overlap the title or each other.
        lx = (L + i * (PW + GAP)) / fig_w
        fig.text(lx, (map_bottom * fig_h + PH + 0.28) / fig_h, label,
                 fontsize=11.5, color=INK, ha="left", va="bottom")
        fig.text(lx, (map_bottom * fig_h + PH + 0.07) / fig_h, note,
                 fontsize=9, color=INK_2, ha="left", va="bottom")

    handles = [Patch(facecolor=RAMP[i], edgecolor="none", label=BIN_LABELS[i])
               for i in range(len(RAMP))]
    leg = fig.legend(handles=handles, loc="lower center", ncol=len(handles),
                     frameon=False, fontsize=9, handlelength=1.5, handleheight=0.9,
                     columnspacing=1.0, bbox_to_anchor=(0.5, (FOOTER + 0.04) / fig_h),
                     title="Harvested area per 5-arcmin grid cell (ha)")
    leg.get_title().set_fontsize(9)
    leg.get_title().set_color(INK_2)
    for t in leg.get_texts():
        t.set_color(INK_2)

    fig.text(L / fig_w, 1 - 0.34 / fig_h, spec["title"],
             fontsize=15.5, color=INK, ha="left", va="top")
    fig.text(L / fig_w, 1 - 0.63 / fig_h, spec["subtitle"],
             fontsize=9.5, color=INK_2, ha="left", va="top")
    # Wrap the footnote to the actual figure width -- at 7.5 pt roughly 14
    # characters fit per inch -- so it cannot run off the right edge.
    wrap = max(60, int((fig_w - L - R) * 14))
    foot = "\n".join(
        line
        for para in ("Cells carry \u2265 25 ha of maize or soybean. Class breaks are "
                     "identical in every panel and in both regional figures, and both "
                     "figures are drawn at the same map scale, so colour and extent are "
                     "comparable throughout.",
                     spec["note"])
        for line in textwrap.wrap(para, wrap))
    fig.text(L / fig_w, 0.10 / fig_h, foot,
             fontsize=7.5, color=MUTED, ha="left", va="bottom")

    p = Path(out_dir) / f"{spec['key']}_crop-area.png"
    fig.savefig(p, dpi=200, facecolor=SURFACE)
    plt.close(fig)
    print("wrote", p, f"({fig_w:.1f}x{fig_h:.1f} in)")
    return p


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("regions", nargs="*", default=list(REGIONS), help=f"any of {list(REGIONS)}")
    ap.add_argument("--out", required=True, help="output folder")
    a = ap.parse_args(argv)
    Path(a.out).mkdir(parents=True, exist_ok=True)
    for k in a.regions:
        draw(REGIONS[k], a.out)


if __name__ == "__main__":
    main()
