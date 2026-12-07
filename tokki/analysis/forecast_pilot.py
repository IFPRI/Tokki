#!/usr/bin/env python3
"""In-season yield outlook from member runs on spliced forecast weather (tokki.weather.forecast_splice).

    python -m tokki.analysis.forecast_pilot --iso3 bra --runs 'pilot-m*' --mean-run pilot-mean \\
        --weather 2026-12-04_mt-pilot --season 2026 --out DIR [--cell 5172529] [--lang ko|en]
        [--obs-dir runs/bra/<run>/analysis-obs-dt2020 --obs-slot SB [--obs-admin1 51]]

Each member run simulates sowing years first..season on the same cells; history years are identical
across members, so the historical distribution comes from the first member. Writes to DIR:
  outlook.csv              per member: area-weighted yield of the forecast season
  summary.json             history mean/sd/terciles, forecast percentiles, tercile probabilities, and
                           the RDA call (tokki.analysis.rda_tercile): "rda" against the Olympic mean and SD of
                           the five previous simulated seasons; with --obs-dir also "rda_trend", the same with
                           the observed technology trend (linear fit to the observed series of --obs-slot,
                           national or --obs-admin1, years before the season only) added to the simulated
                           seasons. This is how RDA scores the forecast, so rda_trend is the delivered call.
  fig_splice.png           one cell: cumulative rain and daily TMAX from sowing, coloured by tier
  fig_outlook.png          history (1995-) vs the forecast-season member distribution
Results are unpublished (Internal Use): write DIR under the data root.
"""
from __future__ import annotations

import argparse
import glob
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from tokki import paths  # noqa: E402
from tokki.analysis import rda_tercile  # noqa: E402
from tokki.weather.wth import read_wth_data  # noqa: E402

INK, MUTED, GRID = "#0b0b0b", "#52514e", "#e4e3df"
C_OBS, C_WN3, C_SEAS, C_HIST = "#52514e", "#eb6834", "#2a78d6", "#8a8984"


def result_csv(run_dir: Path) -> Path:
    return Path(sorted(glob.glob(str(run_dir / "result" / "*.csv")))[0])


def season_yields(csv: Path) -> pd.DataFrame:
    d = pd.read_csv(csv, usecols=["SoilProfileID", "PDAT", "MDAT", "HWAH", "Area_ha"])
    d = d[(d.PDAT > 0) & (d.Area_ha > 0)]
    d["year"] = d.PDAT // 1000
    d["HWAH"] = d.HWAH.clip(lower=0)
    g = d.assign(w=d.HWAH * d.Area_ha).groupby("year")[["w", "Area_ha"]].sum()
    return (g.w / g.Area_ha).rename("yield").reset_index()


def harvest_offset(csv: Path) -> int:
    """1 when the crop is mostly sown after day 180 (harvested the next calendar year), else 0."""
    d = pd.read_csv(csv, usecols=["PDAT", "Area_ha"])
    d = d[(d.PDAT > 0) & (d.Area_ha > 0)]
    return int(np.average(d.PDAT % 1000, weights=d.Area_ha) > 180)


def rda_calls(hist: pd.Series, fc: pd.Series, season: int, obs_dir=None, obs_slot=None, obs_admin1=None,
              offset: int = 0) -> dict:
    """RDA calls for the forecast members, without and (given observed statistics) with the trend."""
    out = {"rda": rda_tercile.classify_forecast(hist, fc.values, season)}
    if obs_dir:
        lv = rda_tercile.load_levels(Path(obs_dir))
        df = lv["admin1" if obs_admin1 else "national"]
        df = df[df.slot == obs_slot]
        if obs_admin1:
            df = df[df.unit == str(obs_admin1)]
        if df.empty:
            raise SystemExit(f"no observed series for slot {obs_slot} / admin1 {obs_admin1} in {obs_dir}")
        o = df.set_index("harvest_year").obs.sort_index()
        o.index = o.index - offset                     # harvest year -> sowing year, as in the simulated series
        r = rda_tercile.classify_forecast(hist, fc.values, season, rda_tercile.trend_adjuster(o))
        h = o[o.index < season]
        b, a = np.polyfit(h.index.values.astype(float), h.values.astype(float), 1)
        r.update({"trend_pct_per_year": round(100 * b / (a + b * season), 2),
                  "trend_obs_years": [int(h.index.min()) + offset, int(h.index.max()) + offset],
                  "trend_source": f"{Path(obs_dir).name} {obs_slot} " + (f"admin1 {obs_admin1}" if obs_admin1 else "national")})
        out["rda_trend"] = r
    return out


def _font(lang):
    if lang != "ko":
        return "DejaVu Sans"
    from tokki.analysis.prelim_figures import _korean_font
    return [_korean_font(), "DejaVu Sans"]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--iso3", required=True)
    ap.add_argument("--runs", required=True, help="glob of member run ids under runs/<iso3>/")
    ap.add_argument("--mean-run")
    ap.add_argument("--weather", required=True, help="spliced weather set name")
    ap.add_argument("--season", type=int, required=True, help="forecast sowing year")
    ap.add_argument("--cell", type=int, help="cell for the splice figure (default: first)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--lang", default="ko", choices=["ko", "en"])
    ap.add_argument("--obs-dir", help="analysis-obs directory (tokki.analysis.obs_compare) for the trend")
    ap.add_argument("--obs-slot", help="observed slot in --obs-dir, e.g. SB")
    ap.add_argument("--obs-admin1", help="admin1 id for a sub-national trend (default: national series)")
    a = ap.parse_args(argv)
    if a.obs_dir and not a.obs_slot:
        ap.error("--obs-dir needs --obs-slot")
    ko = a.lang == "ko"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rdir = paths.REPO / "runs" / a.iso3
    runs = sorted(p for p in rdir.glob(a.runs) if p.is_dir())
    ys = {r.name: season_yields(result_csv(r)) for r in runs}
    first = ys[runs[0].name]
    hist = first[first.year < a.season].set_index("year")["yield"]
    for k, v in ys.items():   # history must be identical across members
        h = v[v.year < a.season].set_index("year")["yield"]
        if not np.allclose(h.values, hist.values):
            raise SystemExit(f"history differs in {k}: members must share tiers 1-3")
    fc = pd.Series({k: float(v.loc[v.year == a.season, "yield"].iloc[0]) for k, v in ys.items()}, name="yield")
    fc.rename_axis("run").to_csv(out / "outlook.csv")
    mean_run = None
    if a.mean_run:
        mv = season_yields(result_csv(rdir / a.mean_run))
        mean_run = float(mv.loc[mv.year == a.season, "yield"].iloc[0])
    t1, t2 = np.quantile(hist.values, [1 / 3, 2 / 3])
    summ = {"season": a.season, "members": int(len(fc)), "history_years": [int(hist.index.min()), int(hist.index.max())],
            "history_mean": round(float(hist.mean())), "history_sd": round(float(hist.std())),
            "history_terciles": [round(float(t1)), round(float(t2))],
            "forecast_p10_p50_p90": [round(float(q)) for q in np.quantile(fc.values, [0.1, 0.5, 0.9])],
            "forecast_mean": round(float(fc.mean())), "mean_weather_run": None if mean_run is None else round(mean_run),
            "p_below": round(float((fc < t1).mean()), 2), "p_normal": round(float(((fc >= t1) & (fc <= t2)).mean()), 2),
            "p_above": round(float((fc > t2).mean()), 2),
            "forecast_vs_history_mean_pct": round(100 * (float(fc.median()) / float(hist.mean()) - 1), 1)}
    summ.update(rda_calls(hist, fc, a.season, a.obs_dir, a.obs_slot, a.obs_admin1,
                          harvest_offset(result_csv(runs[0]))))
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ, indent=1))

    plt.rcParams.update({"font.family": _font(a.lang), "axes.unicode_minus": False, "font.size": 9,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": MUTED,
                         "xtick.color": MUTED, "ytick.color": MUTED})

    # ---- outlook figure
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.axhspan(t1 / 1000, t2 / 1000, color=GRID, lw=0)
    ax.plot(hist.index, hist.values / 1000, color=C_HIST, marker="o", ms=3.5, lw=1.2)
    x = np.full(len(fc), a.season) + np.random.default_rng(0).uniform(-0.25, 0.25, len(fc))
    ax.scatter(x, fc.values / 1000, s=14, color=C_SEAS, alpha=0.6, edgecolor="white", lw=0.5, zorder=3)
    q = np.quantile(fc.values, [0.1, 0.5, 0.9]) / 1000
    ax.plot([a.season + 0.45] * 2, [q[0], q[2]], color=C_SEAS, lw=2)
    ax.plot([a.season + 0.35, a.season + 0.55], [q[1]] * 2, color=C_SEAS, lw=2)
    ax.set_xlim(hist.index.min() - 1, a.season + 1.5)
    ax.set_ylim(0, max(hist.max(), fc.max()) / 1000 * 1.15)
    ax.grid(axis="y", color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    ax.set_ylabel("수량 (t/ha, 건물중)" if ko else "Yield (t/ha, dry)")
    ax.set_xlabel("파종 연도" if ko else "Sowing year")
    lab = (f"{a.season}/{(a.season + 1) % 100:02d} 전망({hist.index.min()}~{hist.index.max()}년 3분위 기준): 하위 {summ['p_below']:.0%} · 평년 {summ['p_normal']:.0%} · "
           f"상위 {summ['p_above']:.0%} (멤버 {len(fc)}개)" if ko else
           f"{a.season}/{(a.season + 1) % 100:02d} outlook vs {hist.index.min()}-{hist.index.max()} terciles: below {summ['p_below']:.0%} · normal "
           f"{summ['p_normal']:.0%} · above {summ['p_above']:.0%} ({len(fc)} members)")
    ax.text(0.99, 0.04, lab, transform=ax.transAxes, ha="right", fontsize=9, color=INK)
    rk = "rda_trend" if "rda_trend" in summ else "rda"
    r = summ[rk]
    lab2 = (f"RDA 판정{'(기술 추세 반영)' if rk == 'rda_trend' else ''}: 하위 {r['p_below']:.0%} · 평년 {r['p_normal']:.0%} · "
            f"상위 {r['p_above']:.0%} (평년 범위 {r['normal_band'][0]:,}–{r['normal_band'][1]:,} kg/ha)" if ko else
            f"RDA call{' (with technology trend)' if rk == 'rda_trend' else ''}: below {r['p_below']:.0%} · normal "
            f"{r['p_normal']:.0%} · above {r['p_above']:.0%} (normal band {r['normal_band'][0]:,}–{r['normal_band'][1]:,} kg/ha)")
    ax.text(0.99, 0.11, lab2, transform=ax.transAxes, ha="right", fontsize=9, color=INK)
    h = [plt.Line2D([], [], color=C_HIST, marker="o", ms=3.5, lw=1.2),
         plt.Line2D([], [], color=C_SEAS, marker="o", lw=0, ms=4), plt.Rectangle((0, 0), 1, 1, color=GRID)]
    ax.legend(h, ["과거 모의(관측 기상)", "전망 앙상블 멤버", "평년 범위(3분위 중간)"] if ko else
              ["Simulated, observed weather", "Forecast members", "Normal tercile"],
              loc="upper left", frameon=False, ncol=3, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(out / "fig_outlook.png", dpi=200)
    plt.close(fig)

    # ---- splice figure (one cell)
    wdir = paths.DATA / a.iso3 / "weather" / a.weather
    src = json.loads((wdir / "_source.json").read_text())["seams"][0]
    cells = sorted(p.stem for p in (wdir / "m00").glob("*.WTH"))
    cell = str(a.cell) if a.cell else cells[0]
    s0 = pd.Timestamp(f"{a.season}-09-01")
    p_end, w_end, end = (pd.Timestamp(src[k]) for k in ("power_end", "wn3_end", "end"))
    asof = pd.Timestamp(json.loads((wdir / "_source.json").read_text())["as_of"])

    def load(m):
        w = read_wth_data(wdir / m / f"{cell}.WTH")
        w["date"] = pd.to_datetime(w.DATE.astype(str), format="%Y%j")
        return w[(w.date >= s0) & (w.date <= end)].reset_index(drop=True)

    mem = [load(m) for m in sorted(p.name for p in wdir.iterdir() if p.is_dir() and p.name.startswith("m"))]
    base = mem[0]
    clim = []
    hw = read_wth_data(wdir / "m00" / f"{cell}.WTH")
    hw["date"] = pd.to_datetime(hw.DATE.astype(str), format="%Y%j")
    for yr in range(1995, a.season):
        c = hw[(hw.date >= pd.Timestamp(f"{yr}-09-01")) & (hw.date <= pd.Timestamp(f"{yr + 1}-{end:%m-%d}"))]
        clim.append(c.RAIN.cumsum().values[: len(base)])
    n = min(len(c) for c in clim)
    clim = np.array([c[:n] for c in clim])
    fig, axes = plt.subplots(2, 1, figsize=(10, 6.2), sharex=True, gridspec_kw={"height_ratios": [1.6, 1]})
    ax = axes[0]
    dd = base.date[:n]
    ax.fill_between(dd, np.percentile(clim, 10, 0), np.percentile(clim, 90, 0), color=GRID, lw=0)
    cum = np.array([m.RAIN.cumsum().values for m in mem])
    obs = base.date <= w_end
    for k in range(len(mem)):
        ax.plot(base.date[~obs], cum[k][~obs], color=C_SEAS, lw=0.6, alpha=0.35)
    ax.plot(base.date[base.date <= p_end], cum[0][base.date <= p_end], color=C_OBS, lw=2.2)
    sel = (base.date > p_end) & (base.date <= w_end)
    ax.plot(base.date[sel | (base.date == p_end)], cum[0][sel | (base.date == p_end)], color=C_WN3, lw=2.2)
    ax.set_ylabel("누적 강수 (mm, 9월 1일부터)" if ko else "Cumulative rain (mm, from 1 Sep)")
    for ax_ in axes:
        for t in (p_end, w_end):
            ax_.axvline(t, color=MUTED, lw=0.7, ls=":")
        ax_.axvline(asof, color=INK, lw=0.9)
        ax_.grid(axis="y", color=GRID, lw=0.6)
        ax_.set_axisbelow(True)
    axes[0].text(asof, axes[0].get_ylim()[1] * 0.98, " 전망 시점" if ko else " forecast date", fontsize=8, va="top")
    ax = axes[1]
    tm = np.array([m.TMAX.values for m in mem])
    roll = lambda v: pd.Series(v).rolling(7, min_periods=1, center=True).mean().values  # noqa: E731
    ax.fill_between(base.date[~obs], roll(np.percentile(tm, 10, 0))[~obs], roll(np.percentile(tm, 90, 0))[~obs],
                    color=C_SEAS, alpha=0.25, lw=0)
    ax.plot(base.date[~obs], roll(np.median(tm, 0))[~obs], color=C_SEAS, lw=1.5)
    ax.plot(base.date[base.date <= p_end], roll(tm[0])[base.date <= p_end], color=C_OBS, lw=1.5)
    ax.plot(base.date[sel], roll(tm[0])[sel], color=C_WN3, lw=1.5)
    ax.set_ylabel("최고기온 (°C, 7일 이동평균)" if ko else "TMAX (°C, 7-day mean)")
    h = [plt.Line2D([], [], color=C_OBS, lw=2.2), plt.Line2D([], [], color=C_WN3, lw=2.2),
         plt.Line2D([], [], color=C_SEAS, lw=1.2), plt.Rectangle((0, 0), 1, 1, color=GRID)]
    axes[0].legend(h, ["NASA POWER(관측)", "WeatherNext 3(최근 분석·15일 예보)", "ECMWF EC46·SEAS5 멤버(보정)",
                       "과거 1995~2025년 범위(10~90%)"] if ko else
                   ["NASA POWER (observed)", "WeatherNext 3 (recent + 15-day forecast)",
                    "ECMWF EC46/SEAS5 members (re-levelled)", "1995-2025 range (10-90%)"],
                   loc="upper left", frameon=False, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(out / "fig_splice.png", dpi=200)
    plt.close(fig)
    print(out / "fig_outlook.png", out / "fig_splice.png", f"cell {cell}")


if __name__ == "__main__":
    main()
