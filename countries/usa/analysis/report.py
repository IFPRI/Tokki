#!/usr/bin/env python3
"""Self-contained HTML summary of one analysis folder (figures inlined).

Data-driven successor to the old build_report.py: same layout and palette, but
every number comes from metrics_summary.csv / qc.json, and the run-specific
narrative of the original (written for the 2021-2025 v1 run) is left out.

Usage: python countries/usa/analysis/report.py <analysis-dir>
"""
from __future__ import annotations

import base64
import html
import json
import sys
from pathlib import Path

import pandas as pd

CROPS = [("MZ", "Corn", "corn"), ("SB", "Soybean", "soy")]
FIGS = [("scatter_county", "Simulated vs. NASS county yields, coloured by year. Dashed line is 1:1."),
        ("timeseries_national", "Area-weighted yield over the matched county footprint."),
        ("bias_map_county", "Mean bias (sim − obs) per county, pooled over years. "
                            "Red = model too low, blue = too high; grey = no matched data.")]

CSS = """
:root{--bg:#f7f6f1;--surface:#fff;--surface2:#f1efe6;--ink:#1c1e18;--muted:#6b6f63;--border:#e4e1d5;
 --accent:#8a6d1f;--corn:#c98a1a;--soy:#4a7c3f;--neg:#b2432f;--pos:#2f6fa5}
@media(prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;
 --ink:#eae8dd;--muted:#9a9d8e;--border:#2e3225;--accent:#d8b45a;--corn:#d9a13e;--soy:#7bab5f;--neg:#d1694f;--pos:#5f95c8}}
:root[data-theme=dark]{--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;--ink:#eae8dd;--muted:#9a9d8e;
 --border:#2e3225;--accent:#d8b45a;--corn:#d9a13e;--soy:#7bab5f;--neg:#d1694f;--pos:#5f95c8}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
 font-family:ui-sans-serif,system-ui,sans-serif}
.wrap{max-width:1040px;margin:0 auto;padding:40px 16px 60px}
.eyebrow{color:var(--accent);font-size:12px;letter-spacing:.08em;text-transform:uppercase;margin:0}
h1{font-size:28px;margin:8px 0 6px}h2{font-size:19px;margin:40px 0 12px}
.meta{color:var(--muted);font-size:13px;display:flex;gap:18px;flex-wrap:wrap}.meta b{color:var(--ink)}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px;margin-top:24px}
.stat{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:16px}
.stat .k{font-size:12px;color:var(--muted)}.stat .v{font-size:26px;font-weight:650;margin:4px 0}
.stat .s{font-size:12px;color:var(--muted)}
figure{margin:0 0 20px}figure img{width:100%;height:auto;border:1px solid var(--border);border-radius:10px;background:#fff}
figcaption{font-size:13px;color:var(--muted);margin-top:8px}
.twrap{overflow-x:auto;border:1px solid var(--border);border-radius:12px;margin-bottom:16px}
table{border-collapse:collapse;width:100%;font-size:13px;background:var(--surface)}
caption{text-align:left;color:var(--muted);padding:10px 14px}
th,td{padding:7px 12px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap}
thead th{font-size:11px;text-transform:uppercase;color:var(--muted);background:var(--surface2)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.neg{color:var(--neg)}.pos{color:var(--pos)}.pct{color:var(--muted);font-size:11px;margin-left:6px}
tr.pooled td{font-weight:700;background:var(--surface2)}
.chip{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:6px}
.chip.corn{background:var(--corn)}.chip.soy{background:var(--soy)}
.foot{margin-top:40px;font-size:12px;color:var(--muted);border-top:1px solid var(--border);padding-top:16px}
"""


def _b64(p: Path) -> str:
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()


def _table(met: pd.DataFrame, level: str, span: str) -> str:
    body = ""
    for code, name, cls in CROPS:
        sub = met[(met.level == level) & (met.CropCode == code)].copy()
        if sub.empty:
            continue
        sub["o"] = sub.WYEAR.apply(lambda x: 9999 if str(x) == "ALL" else int(x))
        sub = sub.sort_values("o")
        for i, (_, r) in enumerate(sub.iterrows()):
            pooled = str(r.WYEAR) == "ALL"
            bp = r.bias_ME / r.obs_mean * 100
            crop = f'<span class="chip {cls}"></span>{name}' if i == 0 else ""
            body += (f'<tr{" class=pooled" if pooled else ""}><td>{crop}</td>'
                     f'<td>{span if pooled else r.WYEAR}</td><td class="num">{int(r.n)}</td>'
                     f'<td class="num">{r.obs_mean:,.0f}</td><td class="num">{r.sim_mean:,.0f}</td>'
                     f'<td class="num {"neg" if r.bias_ME < 0 else "pos"}">{r.bias_ME:+,.0f}'
                     f'<span class="pct">{bp:+.0f}%</span></td><td class="num">{r.RMSE:,.0f}</td>'
                     f'<td class="num">{r.RRMSE_pct:.0f}%</td><td class="num">{r.R2:.2f}</td>'
                     f'<td class="num">{r.slope:.2f}</td></tr>')
    head = "".join(f'<th{" class=num" if i > 1 else ""}>{h}</th>' for i, h in enumerate(
        ["Crop", "Year", "n", "Obs", "Sim", "Bias", "RMSE", "RRMSE", "R²", "Slope"]))
    return f"<thead><tr>{head}</tr></thead><tbody>{body}</tbody>"


def build(adir, run_label: str = "") -> Path:
    adir = Path(adir)
    met = pd.read_csv(adir / "metrics_summary.csv", dtype={"WYEAR": str})
    qc = json.loads((adir / "qc.json").read_text()) if (adir / "qc.json").is_file() else {}
    yrs = sorted(int(y) for y in met.WYEAR.unique() if y != "ALL")
    span = f"{yrs[0]}–{yrs[-1]}" if yrs else ""
    stats = ""
    for code, name, _ in CROPS:
        r = met[(met.level == "county") & (met.CropCode == code) & (met.WYEAR == "ALL")]
        if r.empty:
            continue
        r = r.iloc[0]
        bp = r.bias_ME / r.obs_mean * 100
        stats += (f'<div class="stat"><div class="k">{name} bias (county, pooled)</div>'
                  f'<div class="v {"neg" if bp < 0 else "pos"}">{bp:+.0f}%</div>'
                  f'<div class="s">{r.bias_ME:+,.0f} kg/ha vs NASS</div></div>'
                  f'<div class="stat"><div class="k">{name} county R²</div><div class="v">{r.R2:.2f}</div>'
                  f'<div class="s">RRMSE {r.RRMSE_pct:.0f}% · slope {r.slope:.2f}</div></div>')
    n_pairs = int(met[(met.level == "county") & (met.WYEAR == "ALL")].n.sum())
    j = qc.get("county_join", {})
    figs = ""
    for i, (n, cap) in enumerate(FIGS, 1):
        p = adir / "figs" / f"{n}.png"
        if p.is_file():
            figs += (f'<figure><img alt="{html.escape(cap)}" src="{_b64(p)}"/>'
                     f'<figcaption><b>Fig {i}.</b> {html.escape(cap)}</figcaption></figure>')
    label = html.escape(run_label or qc.get("source", adir.parent.name))
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Tokki NASS Comparison</title><style>{CSS}</style></head><body><div class="wrap">
<p class="eyebrow">Tokki · DSSAT yield validation</p>
<h1>Simulated vs. NASS corn &amp; soybean yields, {span}</h1>
<div class="meta"><span>Run <b>{label}</b></span><span><b>{n_pairs:,}</b> county-year pairs</span>
<span><b>{j.get('cells_matched', 0):,}</b> cells matched to counties</span>
<span>Yields on a <b>dry-matter</b> basis (kg/ha)</span></div>
<div class="stats">{stats}</div>
<h2>Figures</h2>{figs}
<h2>Metrics</h2>
<div class="twrap"><table><caption>County level. Bias = sim − obs (kg/ha dry). Bold rows pool all years.
</caption>{_table(met, "county", span)}</table></div>
<div class="twrap"><table><caption>State level.</caption>{_table(met, "state", span)}</table></div>
<p class="foot">Method: 5-arcmin DSSAT yields (HWAH) area-weighted (Area_ha) to county and state;
NASS SURVEY annual yields converted from bu/acre at market moisture to kg/ha dry matter
(corn 15.5%, soybean 13.0%). Pooled metrics are unweighted across county-years. NASS values for the
latest year may be preliminary. Boundaries: US Census cartographic counties (2024).</p>
</div></body></html>"""
    out = adir / "report.html"
    out.write_text(page)
    return out


if __name__ == "__main__":
    print(build(sys.argv[1]))
