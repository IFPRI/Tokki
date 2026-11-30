#!/usr/bin/env python3
"""Assemble the self-contained HTML comparison report."""
import os, base64
import pandas as pd
from tokki import paths  # migrated: paths via tokki.paths

BASE = str(paths.runs("usa") / "legacy" / "analysis")
OUT = f"{BASE}/out"; FIG = f"{OUT}/figs"
met = pd.read_csv(f"{OUT}/metrics_summary.csv")

def b64(p):
    with open(p, "rb") as f:
        return "data:image/png;base64," + base64.b64encode(f.read()).decode()
IMG = {n: b64(f"{FIG}/{n}.png") for n in ["scatter_county", "timeseries_national", "bias_map_county"]}

def row(level, crop, yr):
    r = met[(met.level==level)&(met.CropCode==crop)&(met.WYEAR.astype(str)==str(yr))].iloc[0]
    biaspct = r.bias_ME / r.obs_mean * 100
    return r, biaspct

# headline numbers (county, pooled)
mzc,_ = row("county","MZ","ALL"); sbc,_ = row("county","SB","ALL")
mz_bias = mzc.bias_ME/mzc.obs_mean*100
sb_bias = sbc.bias_ME/sbc.obs_mean*100
n_pairs = int(met[(met.level=="county")&(met.WYEAR=="ALL")].n.sum())

def metrics_table(level):
    crops = [("MZ","Corn","corn"),("SB","Soybean","soy")]
    body = ""
    for code,name,cls in crops:
        sub = met[(met.level==level)&(met.CropCode==code)].copy()
        sub["order"] = sub.WYEAR.apply(lambda x: 9999 if x=="ALL" else int(x))
        sub = sub.sort_values("order")
        for _,r in sub.iterrows():
            allrow = " class=\"pooled\"" if r.WYEAR=="ALL" else ""
            yrlabel = "2021–25" if r.WYEAR=="ALL" else r.WYEAR
            bp = r.bias_ME/r.obs_mean*100
            crop_cell = f'<td class="crop"><span class="chip {cls}"></span>{name}</td>' if r.WYEAR==sub.iloc[0].WYEAR else '<td class="crop"></td>'
            body += (f'<tr{allrow}>{crop_cell}<td>{yrlabel}</td><td class="num">{int(r.n)}</td>'
                     f'<td class="num">{r.obs_mean:,.0f}</td><td class="num">{r.sim_mean:,.0f}</td>'
                     f'<td class="num {"neg" if r.bias_ME<0 else "pos"}">{r.bias_ME:+,.0f}<span class="pct">{bp:+.0f}%</span></td>'
                     f'<td class="num">{r.RMSE:,.0f}</td><td class="num">{r.RRMSE_pct:.0f}%</td>'
                     f'<td class="num">{r.R2:.2f}</td></tr>')
    return body

html = f"""<style>
:root {{
  --bg:#f7f6f1; --surface:#ffffff; --surface2:#f1efe6; --ink:#1c1e18; --muted:#6b6f63;
  --border:#e4e1d5; --accent:#8a6d1f; --corn:#c98a1a; --soy:#4a7c3f;
  --sim:#7a3b8f; --obs:#2e7d46; --neg:#b2432f; --pos:#2f6fa5;
  --shadow:0 1px 2px rgba(30,30,20,.05),0 4px 18px rgba(30,30,20,.05);
}}
@media (prefers-color-scheme:dark){{
  :root{{ --bg:#14160f; --surface:#1c1f17; --surface2:#22261c; --ink:#eae8dd; --muted:#9a9d8e;
    --border:#2e3225; --accent:#d8b45a; --corn:#d9a13e; --soy:#7bab5f;
    --sim:#b07cc4; --obs:#5aa873; --neg:#d1694f; --pos:#5f95c8;}}
}}
:root[data-theme="dark"]{{ --bg:#14160f; --surface:#1c1f17; --surface2:#22261c; --ink:#eae8dd;
  --muted:#9a9d8e; --border:#2e3225; --accent:#d8b45a; --corn:#d9a13e; --soy:#7bab5f;
  --sim:#b07cc4; --obs:#5aa873; --neg:#d1694f; --pos:#5f95c8;
  --shadow:0 1px 2px rgba(0,0,0,.3),0 6px 22px rgba(0,0,0,.35);}}
:root[data-theme="light"]{{ --bg:#f7f6f1; --surface:#ffffff; --surface2:#f1efe6; --ink:#1c1e18;
  --muted:#6b6f63; --border:#e4e1d5; --accent:#8a6d1f; --corn:#c98a1a; --soy:#4a7c3f;
  --sim:#7a3b8f; --obs:#2e7d46; --neg:#b2432f; --pos:#2f6fa5;}}
*{{box-sizing:border-box}}
body{{margin:0}}
.wrap{{max-width:1040px;margin:0 auto;padding:56px 28px 96px;
  font-family:Georgia,"Iowan Old Style",serif;color:var(--ink);background:var(--bg);
  line-height:1.62;font-size:17px;-webkit-font-smoothing:antialiased}}
.sans{{font-family:ui-sans-serif,system-ui,"Segoe UI",Helvetica,Arial,sans-serif}}
.eyebrow{{font-family:ui-sans-serif,system-ui,sans-serif;text-transform:uppercase;
  letter-spacing:.13em;font-size:12px;font-weight:650;color:var(--accent);margin:0 0 10px}}
h1{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:760;font-size:40px;line-height:1.08;
  letter-spacing:-.02em;margin:.1em 0 .35em;text-wrap:balance}}
h2{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:720;font-size:23px;letter-spacing:-.01em;
  margin:0 0 4px;text-wrap:balance}}
.lede{{font-size:20px;color:var(--muted);margin:0 0 8px;max-width:64ch}}
.meta{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);
  display:flex;gap:18px;flex-wrap:wrap;margin-top:18px}}
.meta b{{color:var(--ink);font-weight:640}}
section{{margin-top:52px}}
.head{{display:flex;align-items:baseline;gap:14px;border-bottom:1px solid var(--border);
  padding-bottom:10px;margin-bottom:22px}}
.head .n{{font-family:ui-monospace,monospace;font-size:13px;color:var(--accent);font-weight:600}}
p{{margin:0 0 16px;max-width:68ch}}
/* verdict stat row */
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:30px}}
.stat{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px 18px 16px;
  box-shadow:var(--shadow)}}
.stat .k{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:11.5px;text-transform:uppercase;
  letter-spacing:.08em;color:var(--muted);margin-bottom:8px;font-weight:600}}
.stat .v{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:30px;font-weight:740;letter-spacing:-.02em;
  font-variant-numeric:tabular-nums;line-height:1}}
.stat .s{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted);margin-top:6px}}
.v.neg{{color:var(--neg)}} .v.pos{{color:var(--pos)}}
@media(max-width:720px){{.stats{{grid-template-columns:repeat(2,1fr)}} h1{{font-size:32px}}}}
/* pipeline */
.pipe{{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}}
.step{{background:var(--surface2);border:1px solid var(--border);border-radius:10px;padding:15px 16px}}
.step .n{{font-family:ui-monospace,monospace;font-size:12px;color:var(--accent);font-weight:600}}
.step h3{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:15px;margin:6px 0 4px;font-weight:660}}
.step p{{font-size:14px;color:var(--muted);margin:0;font-family:ui-sans-serif,system-ui,sans-serif;line-height:1.5}}
@media(max-width:720px){{.pipe{{grid-template-columns:1fr}}}}
/* figure */
figure{{margin:0 0 8px}}
figure img{{width:100%;height:auto;border:1px solid var(--border);border-radius:10px;background:var(--surface)}}
figcaption{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);
  margin-top:10px;max-width:74ch}}
figcaption b{{color:var(--ink);font-weight:640}}
/* table */
.twrap{{overflow-x:auto;border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow)}}
table{{border-collapse:collapse;width:100%;font-family:ui-sans-serif,system-ui,sans-serif;font-size:13.5px;
  background:var(--surface)}}
caption{{caption-side:top;text-align:left;font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;
  color:var(--muted);padding:12px 16px 10px;font-weight:560}}
th,td{{padding:9px 14px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap}}
thead th{{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:650;
  background:var(--surface2);position:sticky;top:0}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}
.num.neg{{color:var(--neg)}} .num.pos{{color:var(--pos)}}
.pct{{display:inline-block;min-width:44px;color:var(--muted);font-size:11.5px;margin-left:8px}}
tr.pooled td{{border-top:2px solid var(--border);font-weight:700;background:var(--surface2)}}
td.crop{{font-weight:650}}
.chip{{display:inline-block;width:10px;height:10px;border-radius:3px;margin-right:7px;vertical-align:middle}}
.chip.corn{{background:var(--corn)}} .chip.soy{{background:var(--soy)}}
/* callouts */
.cards{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.card{{background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--accent);
  border-radius:10px;padding:16px 18px;box-shadow:var(--shadow)}}
.card.warn{{border-left-color:var(--neg)}} .card.note{{border-left-color:var(--pos)}}
.card h3{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:15px;margin:0 0 6px;font-weight:670}}
.card p{{font-size:14px;margin:0;font-family:ui-sans-serif,system-ui,sans-serif;color:var(--muted);line-height:1.55}}
@media(max-width:720px){{.cards{{grid-template-columns:1fr}}}}
.legend{{display:flex;gap:20px;flex-wrap:wrap;font-family:ui-sans-serif,system-ui,sans-serif;
  font-size:13px;color:var(--muted);margin:2px 0 20px}}
.legend span{{display:inline-flex;align-items:center;gap:7px}}
.dot{{width:11px;height:11px;border-radius:50%}}
.dot.sim{{background:var(--sim)}} .dot.obs{{background:var(--obs)}}
ul.out{{list-style:none;padding:0;margin:0;font-family:ui-monospace,monospace;font-size:13px}}
ul.out li{{padding:8px 0;border-bottom:1px solid var(--border);display:flex;justify-content:space-between;gap:16px;color:var(--muted)}}
ul.out b{{color:var(--ink);font-weight:600}}
code{{font-family:ui-monospace,monospace;font-size:.86em;background:var(--surface2);padding:1px 6px;border-radius:5px}}
.foot{{margin-top:60px;padding-top:20px;border-top:1px solid var(--border);
  font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted)}}
</style>

<div class="wrap">
  <p class="eyebrow">Tokki · DSSAT yield validation</p>
  <h1>Simulated vs. observed corn &amp; soybean yields, 2021–2025</h1>
  <p class="lede">Area-weighted aggregation of 5-arcmin DSSAT pixel yields to U.S. county and state level, compared against USDA NASS survey statistics.</p>
  <div class="meta">
    <span><b>{n_pairs:,}</b> county-year pairs</span>
    <span><b>47,044</b> pixels · <b>~3,000</b> counties</span>
    <span><b>2</b> crops · <b>5</b> years</span>
    <span>Yields on a <b>dry-matter</b> basis (kg/ha)</span>
  </div>

  <div class="stats">
    <div class="stat"><div class="k">Corn bias (pooled)</div><div class="v neg">{mz_bias:+.0f}%</div><div class="s">{mzc.bias_ME:+,.0f} kg/ha vs NASS</div></div>
    <div class="stat"><div class="k">Soybean bias (pooled)</div><div class="v pos">{sb_bias:+.0f}%</div><div class="s">{sbc.bias_ME:+,.0f} kg/ha vs NASS</div></div>
    <div class="stat"><div class="k">Corn county R²</div><div class="v">{mzc.R2:.2f}</div><div class="s">RRMSE {mzc.RRMSE_pct:.0f}%</div></div>
    <div class="stat"><div class="k">Soybean county R²</div><div class="v">{sbc.R2:.2f}</div><div class="s">RRMSE {sbc.RRMSE_pct:.0f}%</div></div>
  </div>

  <section>
    <div class="head"><span class="n">01</span><h2>The short answer</h2></div>
    <p>The comparison is <b>feasible and now complete</b> — every step ran end-to-end on the merged simulation output. The <code>Area_ha</code> weight added to the merged CSV is what makes the county aggregation possible, and total simulated harvested area (≈33.5 M ha corn, ≈29 M ha soybean per year) matches USDA totals closely, confirming the weight is sound.</p>
    <p>On accuracy, two clear patterns emerge. <b>Corn is biased low</b> by about a fifth nationwide and tracks the year-to-year level but captures little of the county-to-county variation. <b>Soybean is worse</b>: biased high on average, with essentially no spatial skill and a negative sim–obs slope — driven largely by a tail of failed/stressed simulations. Details and caveats below.</p>
  </section>

  <section>
    <div class="head"><span class="n">02</span><h2>How the comparison was built</h2></div>
    <div class="pipe">
      <div class="step"><div class="n">STEP 1–2</div><h3>Load, QC, geolocate</h3><p>381.9k valid pixel-crop-years after dropping failed sims (HWAH ≤ 0). Each pixel point-in-polygon joined to its county — 99.9% matched.</p></div>
      <div class="step"><div class="n">STEP 3</div><h3>Area-weighted aggregate</h3><p>Σ(yield·area)/Σ(area) per county×crop×year and state×crop×year — a production-weighted mean, consistent with how NASS defines a county yield.</p></div>
      <div class="step"><div class="n">STEP 4–5</div><h3>Harmonize &amp; join</h3><p>NASS bu/acre converted to kg/ha dry matter (corn 15.5%, soy 13.0% market moisture removed), then matched on FIPS/state, crop and year.</p></div>
    </div>
  </section>

  <section>
    <div class="head"><span class="n">03</span><h2>County-level agreement</h2></div>
    <p>Each point is one county-year. A perfect model would sit on the dashed 1:1 line. Corn clusters below it (under-prediction); soybean forms a broad vertical smear with a heavy low tail — many counties simulate near-zero regardless of what NASS reports.</p>
    <figure><img alt="Scatter of simulated vs observed yield by county for corn and soybean" src="{IMG['scatter_county']}"/>
      <figcaption><b>Fig 1.</b> Simulated vs. observed county yields, colored by year. Corn sits mostly below the 1:1 line; soybean shows a large low-yield tail and no clear positive relationship.</figcaption></figure>
  </section>

  <section>
    <div class="head"><span class="n">04</span><h2>National trend over time</h2></div>
    <div class="legend"><span><i class="dot obs"></i>NASS observed</span><span><i class="dot sim"></i>Tokki simulated</span></div>
    <p>Aggregated to the national level on the matched county footprint (area-weighted). Corn shows a stable ~2,000 kg/ha low offset every year. Soybean national means are closer, but the model moves the <em>wrong way</em> in 2024–25, rising while NASS holds flat.</p>
    <figure><img alt="National area-weighted yield time series, simulated vs observed" src="{IMG['timeseries_national']}"/>
      <figcaption><b>Fig 2.</b> National area-weighted yield, 2021–2025. The persistent corn gap and the soybean divergence after 2023 are the two headline features.</figcaption></figure>
  </section>

  <section>
    <div class="head"><span class="n">05</span><h2>Where the bias lives</h2></div>
    <p>Mean bias (sim − obs) per county, pooled across years. <span style="color:var(--neg)">Red</span> = model too low, <span style="color:var(--pos)">blue</span> = too high. Corn under-predicts almost everywhere, deepest through the Corn Belt core. Soybean splits geographically: under in the northern Plains, over across the south and east — a spatial signature worth diagnosing.</p>
    <figure><img alt="County-level mean bias maps for corn and soybean" src="{IMG['bias_map_county']}"/>
      <figcaption><b>Fig 3.</b> County mean bias, 2021–2025. Grey counties have no matched data. The corn map is a near-uniform low bias; the soybean map's north–south flip points to a management or moisture-basis effect rather than random error.</figcaption></figure>
  </section>

  <section>
    <div class="head"><span class="n">06</span><h2>Metrics</h2></div>
    <div class="twrap"><table>
      <caption>County-level, sim vs. NASS, kg/ha dry matter. Bias = sim − obs. Bold rows pool all years.</caption>
      <thead><tr><th>Crop</th><th>Year</th><th class="num">n</th><th class="num">Obs</th><th class="num">Sim</th><th class="num">Bias</th><th class="num">RMSE</th><th class="num">RRMSE</th><th class="num">R²</th></tr></thead>
      <tbody>{metrics_table("county")}</tbody>
    </table></div>
    <div style="height:16px"></div>
    <div class="twrap"><table>
      <caption>State-level (complete coverage — NASS suppresses many county values).</caption>
      <thead><tr><th>Crop</th><th>Year</th><th class="num">n</th><th class="num">Obs</th><th class="num">Sim</th><th class="num">Bias</th><th class="num">RMSE</th><th class="num">RRMSE</th><th class="num">R²</th></tr></thead>
      <tbody>{metrics_table("state")}</tbody>
    </table></div>
  </section>

  <section>
    <div class="head"><span class="n">07</span><h2>Caveats &amp; what to check next</h2></div>
    <div class="cards">
      <div class="card warn"><h3>Soybean failed-run tail</h3><p>13% of soybean pixels failed outright (dropped), and ~17% of surviving county-years still simulate &lt;1,000 kg/ha. This tail, not units, drives the poor soybean skill. Check cultivar/soil-water settings before trusting soybean.</p></div>
      <div class="card warn"><h3>Corn low bias</h3><p>A ~21% uniform shortfall often means management (N, planting density, season length) rather than climate. The stable spatial pattern suggests a calibration offset that could be largely correctable.</p></div>
      <div class="card note"><h3>Moisture basis</h3><p>DSSAT HWAH is dry matter; NASS is market moisture. Converted with standard factors (corn 15.5%, soy 13%). If HWAH is not truly 0% moisture, corn bias shifts by ~15%.</p></div>
      <div class="card note"><h3>2025 &amp; coverage</h3><p>2025 NASS values are early estimates and may revise. County matching drops small-coverage counties; a pixel-count floor (e.g. n≥5) would tighten the scatter.</p></div>
    </div>
  </section>

  <section>
    <div class="head"><span class="n">08</span><h2>Outputs</h2></div>
    <ul class="out">
      <li><b>county_comparison.csv</b><span>12,211 rows · sim + obs per FIPS·crop·year</span></li>
      <li><b>state_comparison.csv</b><span>348 rows · sim + obs per state·crop·year</span></li>
      <li><b>metrics_summary.csv</b><span>bias / RMSE / RRMSE / R² / slope</span></li>
      <li><b>sim_county.csv · sim_state.csv</b><span>area-weighted simulated aggregates</span></li>
      <li><b>figs/</b><span>scatter · time series · bias maps (PNG)</span></li>
    </ul>
  </section>

  <p class="foot">Simulation: Tokki/DSSAT, 5-arcmin, 2021–2025 · Reference: USDA NASS QuickStats (survey) · Boundaries: US Census cartographic counties (2024) · Yields compared on a dry-matter basis.</p>
</div>
"""
with open(f"{OUT}/report.html","w") as f:
    f.write(html)
print("wrote", f"{OUT}/report.html", os.path.getsize(f"{OUT}/report.html"), "bytes")
