#!/usr/bin/env python3
"""Figures and table for the preliminary calibration (1차 보정, 2026-12) section of the report.

    python -m tokki.analysis.prelim_figures --out DIR [--lang ko|en]

Reads the obs_compare outputs (``analysis-obs-dt2020``) of the Day 5 full runs listed in RUNS
and writes, to DIR:
  fig_prelim_national.png  national area-weighted yield by harvest year, simulated vs observed
                           (observed scaled to 2020 technology); hold-out years shaded
  fig_prelim_admin1.png    2005-19 bias by state/province, dot area = harvested area
  table_prelim.csv         bias (calibration / hold-out), anomaly r, tercile hit per crop
Results are unpublished (Internal Use): write DIR under the data root, never into the repo.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from tokki import paths  # noqa: E402

# (key, run dir, obs slot, Korean label, English label)
RUNS = [
    ("USA-MZ", "usa/day5-mzsb", "MZ", "미국 옥수수", "USA maize"),
    ("USA-SB", "usa/day5-mzsb", "SB", "미국 콩", "USA soybean"),
    ("USA-WH", "usa/day5-wheat", "WH", "미국 밀", "USA wheat"),
    ("BRA-MZ", "bra/bra-prelim-s2", "MZ_ALL", "브라질 옥수수(1·2기작)", "Brazil maize (both seasons)"),
    ("BRA-SB", "bra/bra-prelim-s2", "SB", "브라질 콩", "Brazil soybean"),
    ("AUS-WH", "aus/day5-aus", "WH", "호주 밀", "Australia wheat"),
    ("ARG-MZ", "arg/day5-arg", "MZ_ALL", "아르헨티나 옥수수(전체)", "Argentina maize (all)"),
    ("ARG-SB", "arg/day5-arg", "SB_ALL", "아르헨티나 콩(전체)", "Argentina soybean (all)"),
    ("UKR-WH", "ukr/day5-ukr", "WH", "우크라이나 밀", "Ukraine wheat"),
]
# extra rows for the table only (season detail)
TABLE_EXTRA = [
    ("BRA-MZ1", "bra/bra-prelim-s2", "MZ", "브라질 옥수수 1기작", "Brazil maize, 1st season"),
    ("BRA-MZ2", "bra/bra-prelim-s2", "MZ2", "브라질 옥수수 2기작(사프리냐)", "Brazil maize, safrinha"),
    ("ARG-SB1", "arg/day5-arg", "SB", "아르헨티나 콩 1작", "Argentina soybean, 1st crop"),
    ("ARG-SB2", "arg/day5-arg", "SB2", "아르헨티나 콩 2작", "Argentina soybean, 2nd crop"),
]
CALIB, HOLD = (2005, 2019), (2020, 2024)
SIM_C, OBS_C, INK, MUTED, GRID = "#2a78d6", "#eb6834", "#0b0b0b", "#52514e", "#e4e3df"

US_ST = {"01": "AL", "05": "AR", "08": "CO", "16": "ID", "17": "IL", "18": "IN", "19": "IA", "20": "KS",
         "26": "MI", "27": "MN", "29": "MO", "30": "MT", "31": "NE", "38": "ND", "39": "OH", "40": "OK",
         "41": "OR", "46": "SD", "48": "TX", "53": "WA", "55": "WI"}
BR_UF = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA",
         "22": "PI", "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA",
         "31": "MG", "32": "ES", "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS",
         "51": "MT", "52": "GO", "53": "DF"}
AR_PROV = {"02": "CABA", "06": "Buenos Aires", "10": "Catamarca", "14": "Córdoba", "18": "Corrientes",
           "22": "Chaco", "26": "Chubut", "30": "Entre Ríos", "34": "Formosa", "38": "Jujuy",
           "42": "La Pampa", "46": "La Rioja", "50": "Mendoza", "54": "Misiones", "58": "Neuquén",
           "62": "Río Negro", "66": "Salta", "70": "San Juan", "74": "San Luis", "78": "Santa Cruz",
           "82": "Santa Fe", "86": "Santiago del Estero", "90": "Tucumán", "94": "Tierra del Fuego"}
# states named in the report text
LABELS = {"USA-MZ": ["KS", "SD", "NE", "IN", "OH"], "USA-SB": ["NE", "MO"],
          "USA-WH": ["WA", "ID", "MT", "KS", "OK"], "BRA-MZ": ["BA", "MT", "RS", "CE"],
          "BRA-SB": ["BA", "GO", "MG"], "ARG-MZ": ["Santiago del Estero", "San Luis"],
          "ARG-SB": ["Santa Fe", "Salta"]}
NAMES = {"usa": US_ST, "bra": BR_UF, "arg": AR_PROV}


def _dir(run):
    return paths.REPO / "runs" / run / "analysis-obs-dt2020"


def _korean_font():
    """Register a Korean font with matplotlib (its cache may not list system fonts)."""
    import subprocess
    from matplotlib import font_manager
    try:
        f = subprocess.run(["fc-match", "-f", "%{file}", "NanumGothic:lang=ko"], capture_output=True,
                           text=True, check=True).stdout.strip()
        font_manager.fontManager.addfont(f)
        return font_manager.FontProperties(fname=f).get_name()
    except (OSError, subprocess.CalledProcessError, RuntimeError):
        raise SystemExit("no Korean font found (install NanumGothic) or use --lang en")


def _style(lang):
    plt.rcParams.update({"font.family": [_korean_font(), "DejaVu Sans"] if lang == "ko" else "DejaVu Sans",
                         "axes.unicode_minus": False, "font.size": 9, "axes.edgecolor": MUTED,
                         "axes.labelcolor": INK, "xtick.color": MUTED, "ytick.color": MUTED,
                         "axes.spines.top": False, "axes.spines.right": False})


def national(out, lang):
    fig, axes = plt.subplots(3, 3, figsize=(10, 8.2), sharex=True)
    for ax, (key, run, slot, ko, en) in zip(axes.flat, RUNS):
        d = pd.read_parquet(_dir(run) / "national.parquet").query("slot == @slot").sort_values("harvest_year")
        d = d[d.harvest_year.between(1995, 2024)]
        ax.axvspan(HOLD[0] - 0.5, HOLD[1] + 0.5, color=GRID, lw=0)
        ax.plot(d.harvest_year, d.sim / 1000, color=SIM_C, lw=2)
        ax.plot(d.harvest_year, d.obs / 1000, color=OBS_C, lw=0, marker="o", ms=4)
        bias = pd.read_csv(_dir(run) / "summary.csv").set_index(["slot", "period"]).at[(slot, "calib"), "bias_pct"]
        ax.set_title(ko if lang == "ko" else en, fontsize=10, color=INK, loc="left")
        lab = "보정기간 편의" if lang == "ko" else "2005-19 bias"
        ax.text(0.02, 0.04, f"{lab} {int(round(bias)):+d}%".replace("+0%", "0%"), transform=ax.transAxes, fontsize=8, color=MUTED)
        ax.set_ylim(0, max(d.sim.max(), d.obs.max()) / 1000 * 1.15)
        ax.grid(axis="y", color=GRID, lw=0.6)
        ax.set_axisbelow(True)
    for ax in axes[:, 0]:
        ax.set_ylabel("수량 (t/ha, 건물중)" if lang == "ko" else "Yield (t/ha, dry)")
    for ax in axes[-1]:
        ax.set_xlabel("수확 연도" if lang == "ko" else "Harvest year")
    h = [plt.Line2D([], [], color=SIM_C, lw=2), plt.Line2D([], [], color=OBS_C, lw=0, marker="o", ms=4),
         plt.Rectangle((0, 0), 1, 1, color=GRID)]
    lab = (["Tokki 모의", "공식 통계(2020년 기술 수준으로 추세 보정)", "검증기간(2020~2024, 보정 미사용)"]
           if lang == "ko" else ["Tokki simulated", "Official statistics (scaled to 2020 technology)",
                                 "Hold-out 2020-24 (not used in calibration)"])
    fig.legend(h, lab, loc="lower center", ncol=3, frameon=False, fontsize=9)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    p = out / "fig_prelim_national.png"
    fig.savefig(p, dpi=200)
    plt.close(fig)
    return p


def admin1(out, lang):
    rows = []
    for key, run, slot, ko, en in RUNS:
        if key[:3] in ("AUS", "UKR"):
            continue
        a = pd.read_parquet(_dir(run) / "admin1.parquet").query("slot == @slot")
        a = a[a.harvest_year.between(*CALIB)].dropna()
        g = a.assign(s=a.sim * a.area_harv_ha, o=a.obs * a.area_harv_ha).groupby("admin1_id").agg(
            s=("s", "sum"), o=("o", "sum"), area=("area_harv_ha", "mean"))
        g["bias"] = 100 * (g.s / g.o - 1)
        g["name"] = [NAMES[run[:3]].get(i, i) for i in g.index]
        g["label"] = ko if lang == "ko" else en
        g["key"] = key
        rows.append(g[g.area > 0].reset_index())
    d = pd.concat(rows)
    labels = list(dict.fromkeys(d.label))
    fig, ax = plt.subplots(figsize=(10, 5.2))
    ax.axvspan(-5, 5, color=GRID, lw=0)
    ax.axvline(0, color=MUTED, lw=0.8)
    for i, lab in enumerate(labels):
        g = d[d.label == lab]
        key = g.key.iloc[0]
        y = len(labels) - 1 - i
        ax.scatter(g.bias.clip(-80, 80), np.full(len(g), y), s=12 + 600 * g.area / d.area.max(),
                   color=SIM_C, alpha=0.55, edgecolor="white", lw=0.8)
        placed = []
        for _, r in g[g["name"].isin(LABELS.get(key, []))].sort_values("bias").iterrows():
            x = max(min(r.bias, 80), -80)
            below = any(abs(x - p) < 5 for p in placed)   # neighbour label too close: put this one below
            placed.append(x)
            ax.annotate(r["name"], (x, y), xytext=(0, -15 if below else 9),
                        textcoords="offset points", ha="center", fontsize=7.5, color=MUTED)
    ax.set_yticks(range(len(labels)), labels[::-1])
    ax.set_xlim(-85, 85)
    ax.set_xlabel("2005~2019년 수량 편의 (%, 모의/관측 - 1; 관측은 2020년 기술 수준)" if lang == "ko"
                  else "2005-19 yield bias (%, sim/obs - 1; observed at 2020 technology)")
    ax.grid(axis="x", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    note = ("원 크기: 수확면적, 음영: ±5%, ±80% 밖은 경계에 표시" if lang == "ko"
            else "Dot area: harvested area; band: ±5%; values beyond ±80% drawn at the edge")
    ax.text(1, -0.16, note, transform=ax.transAxes, ha="right", fontsize=7.5, color=MUTED)
    fig.tight_layout()
    p = out / "fig_prelim_admin1.png"
    fig.savefig(p, dpi=200)
    plt.close(fig)
    return p


def table(out, lang):
    rows = []
    for key, run, slot, ko, en in RUNS + TABLE_EXTRA:
        s = pd.read_csv(_dir(run) / "summary.csv").set_index(["slot", "period"])
        c, h = s.loc[(slot, "calib")], s.loc[(slot, "holdout")]
        rows.append({"key": key, "label": ko if lang == "ko" else en,
                     "obs_calib_kg_ha": round(c.obs_mean), "sim_calib_kg_ha": round(c.sim_mean),
                     "bias_calib_pct": round(c.bias_pct, 2), "bias_holdout_pct": round(h.bias_pct, 2),
                     "anom_r": round(c.anom_r, 2), "tercile_hit": round(c.tercile_hit, 2)})
    t = pd.DataFrame(rows)
    order = [r[0] for r in RUNS]
    t["o"] = [order.index(k[:6]) + (0 if k in order else 0.5) for k in t.key]   # season rows after their crop
    t = t.sort_values(["o", "key"]).drop(columns="o")
    p = out / "table_prelim.csv"
    t.to_csv(p, index=False)
    return p, t


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="ko", choices=["ko", "en"])
    a = ap.parse_args(argv)
    out = Path(a.out)
    if paths.REPO in out.resolve().parents and paths.DATA not in out.resolve().parents:
        raise SystemExit("unpublished results: write under the data root, not into the repo")
    out.mkdir(parents=True, exist_ok=True)
    _style(a.lang)
    print(national(out, a.lang))
    print(admin1(out, a.lang))
    p, t = table(out, a.lang)
    print(p)
    print(t.to_string(index=False))


if __name__ == "__main__":
    main()
