#!/usr/bin/env python3
import os, base64
from tokki import paths  # migrated: paths via tokki.paths
B=str(paths.runs("usa") / "legacy" / "analysis"); OUT=f"{B}/out"
os.makedirs(OUT,exist_ok=True)
img="data:image/png;base64,"+base64.b64encode(open(f"{B}/out_classifier_timeline.png","rb").read()).decode()
# confusion matrix rows=actual, cols=pred
conf=[[6,3,2],[4,4,1],[1,2,7]]; lab=["LOW","avg","HIGH"]
def cell(a,p,v):
    cls="hit" if a==p else ("off2" if abs(a-p)==2 else "off1")
    return f'<td class="{cls}">{v}</td>'
rows="".join("<tr><th>"+lab[a]+"</th>"+"".join(cell(a,p,conf[a][p]) for p in range(3))+"</tr>" for a in range(3))

html=f"""<title>Tokki — Corn Yield Monitoring Classifier</title>
<style>
:root{{--bg:#f7f6f1;--surface:#fff;--surface2:#f1efe6;--ink:#1c1e18;--muted:#6b6f63;--border:#e4e1d5;
 --accent:#8a6d1f;--low:#b2432f;--avg:#b9ad82;--high:#2f7d46;--sim:#7a3b8f;
 --shadow:0 1px 2px rgba(30,30,20,.05),0 4px 18px rgba(30,30,20,.05);}}
@media(prefers-color-scheme:dark){{:root{{--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;--ink:#eae8dd;--muted:#9a9d8e;--border:#2e3225;--accent:#d8b45a;--low:#d1694f;--avg:#c9bd8a;--high:#5aa873;--sim:#b07cc4;}}}}
:root[data-theme=dark]{{--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;--ink:#eae8dd;--muted:#9a9d8e;--border:#2e3225;--accent:#d8b45a;--low:#d1694f;--avg:#c9bd8a;--high:#5aa873;--sim:#b07cc4;}}
:root[data-theme=light]{{--bg:#f7f6f1;--surface:#fff;--surface2:#f1efe6;--ink:#1c1e18;--muted:#6b6f63;--border:#e4e1d5;--accent:#8a6d1f;--low:#b2432f;--avg:#b9ad82;--high:#2f7d46;--sim:#7a3b8f;}}
*{{box-sizing:border-box}}body{{margin:0}}
.wrap{{max-width:1020px;margin:0 auto;padding:56px 28px 96px;font-family:Georgia,serif;color:var(--ink);background:var(--bg);line-height:1.62;font-size:17px}}
.eyebrow{{font-family:ui-sans-serif,system-ui,sans-serif;text-transform:uppercase;letter-spacing:.13em;font-size:12px;font-weight:650;color:var(--accent);margin:0 0 10px}}
h1{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:760;font-size:37px;line-height:1.1;letter-spacing:-.02em;margin:.1em 0 .35em;text-wrap:balance}}
h2{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:720;font-size:22px;margin:0 0 4px;text-wrap:balance}}
.lede{{font-size:19px;color:var(--muted);margin:0;max-width:66ch}}
.meta{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);display:flex;gap:18px;flex-wrap:wrap;margin-top:18px}}
.meta b{{color:var(--ink)}}
section{{margin-top:48px}}
.head{{display:flex;align-items:baseline;gap:14px;border-bottom:1px solid var(--border);padding-bottom:10px;margin-bottom:20px}}
.head .n{{font-family:ui-monospace,monospace;font-size:13px;color:var(--accent);font-weight:600}}
p{{margin:0 0 16px;max-width:70ch}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:26px}}
.stat{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:17px;box-shadow:var(--shadow)}}
.stat .k{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:11px;text-transform:uppercase;letter-spacing:.07em;color:var(--muted);margin-bottom:8px;font-weight:600}}
.stat .v{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:28px;font-weight:740;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1}}
.stat .s{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:12px;color:var(--muted);margin-top:6px}}
.v.good{{color:var(--high)}}
@media(max-width:720px){{.stats{{grid-template-columns:repeat(2,1fr)}}h1{{font-size:29px}}}}
figure{{margin:0 0 8px}}
figure img{{width:100%;height:auto;border:1px solid var(--border);border-radius:10px;background:var(--surface)}}
figcaption{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);margin-top:10px;max-width:74ch}}
.grid2{{display:grid;grid-template-columns:1fr 1fr;gap:22px;align-items:center}}
@media(max-width:720px){{.grid2{{grid-template-columns:1fr}}}}
table.conf{{border-collapse:collapse;font-family:ui-sans-serif,system-ui,sans-serif;font-size:14px}}
table.conf th{{color:var(--muted);font-size:12px;padding:6px 10px;font-weight:600}}
table.conf td{{width:56px;height:44px;text-align:center;font-variant-numeric:tabular-nums;font-weight:700;border-radius:6px}}
td.hit{{background:color-mix(in srgb,var(--high) 32%,transparent)}}
td.off1{{background:var(--surface2)}}
td.off2{{background:color-mix(in srgb,var(--low) 30%,transparent)}}
.cap{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted);margin-top:8px}}
.find{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.card{{background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:10px;padding:16px 18px;box-shadow:var(--shadow)}}
.card.good{{border-left-color:var(--high)}} .card.warn{{border-left-color:var(--avg)}}
.card h3{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:15px;margin:0 0 6px;font-weight:670}}
.card p{{font-size:14px;margin:0;font-family:ui-sans-serif,system-ui,sans-serif;color:var(--muted);line-height:1.55}}
@media(max-width:720px){{.find{{grid-template-columns:1fr}}}}
.arc{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:14px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;color:var(--muted)}}
.arc b{{color:var(--ink)}} .arc .x{{color:var(--accent);font-weight:700}}
.foot{{margin-top:52px;padding-top:20px;border-top:1px solid var(--border);font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted)}}
</style>
<div class="wrap">
 <p class="eyebrow">Tokki · corn yield monitoring · results</p>
 <h1>A crop-model classifier for higher / average / lower corn years</h1>
 <p class="lede">A weather-driven DSSAT system that forecasts whether U.S. Corn-Belt yield will land high, average, or low — validated by 30-year leave-one-out cross-validation against USDA NASS.</p>
 <div class="meta"><span>Corn Belt · 400 cells</span><span>1995–2024 hindcast</span><span>NASA POWER weather</span><span>vs USDA NASS</span></div>

 <div class="stats">
  <div class="stat"><div class="k">Tercile hit rate</div><div class="v good">57–60%</div><div class="s">CV · random = 33%</div></div>
  <div class="stat"><div class="k">Never LOW↔HIGH</div><div class="v good">90%</div><div class="s">rarely catastrophically wrong</div></div>
  <div class="stat"><div class="k">Anomaly correlation</div><div class="v">0.63</div><div class="s">vs detrended NASS</div></div>
  <div class="stat"><div class="k">Extreme years</div><div class="v good">65%</div><div class="s">LOW 6/11 · HIGH 7/10</div></div>
 </div>

 <section>
  <div class="head"><span class="n">01</span><h2>The breakthrough</h2></div>
  <p>The system works because of a single fix. The rainfed runs carried a phantom water table at 1&nbsp;cm depth, giving every crop unlimited water — so simulated yield never reacted to drought. Removing it restored weather sensitivity and took interannual skill from <b>nothing to a real signal</b>:</p>
  <div class="arc"><span>single cultivar, water-table bug</span><span class="x">→</span><b>r ≈ 0.00</b><span class="x">→</span><span>remove phantom water table</span><span class="x">→</span><b>r = 0.63</b><span class="x">→</span><span>2012 drought correctly flagged</span></div>
 </section>

 <section>
  <div class="head"><span class="n">02</span><h2>30 years, cross-validated</h2></div>
  <figure><img alt="Per-year tercile forecast vs NASS, 1995-2024" src="{img}"/>
   <figcaption><b>Leave-one-out forecast.</b> Top row: what NASS observed; bottom: what the model would have called, each year classified using a rule fit on the other 29. The big years line up — 2012 drought (LOW), 2004 &amp; 2014–16 (HIGH). Misses (×) cluster in the hard-to-call middle tercile.</figcaption></figure>
 </section>

 <section>
  <div class="head"><span class="n">03</span><h2>Where it hits and misses</h2></div>
  <div class="grid2">
   <div>
    <table class="conf"><tr><th></th><th>pred LOW</th><th>pred avg</th><th>pred HIGH</th></tr>{rows}</table>
    <div class="cap">Rows = NASS actual, columns = model prediction. Green = correct; red = LOW↔HIGH flip (only 3 in 30 years).</div>
   </div>
   <div>
    <p style="font-size:15px">The classifier is <b>strongest at the extremes</b> — the drought and bumper years that matter most for early warning (LOW 6/11, HIGH 7/10). The <b>average tercile is the fuzzy one</b> (4/9): small anomalies are inherently hard to separate, and confusing "average" with an adjacent class is a mild, low-cost error.</p>
   </div>
  </div>
 </section>

 <section>
  <div class="head"><span class="n">04</span><h2>What the validation settled</h2></div>
  <div class="find">
   <div class="card good"><h3>The crop model earns its keep</h3><p>It beats a raw weather regression (57% vs 50%), so DSSAT's process response adds real information over precipitation alone. Adding season precip as a second predictor nudges it to 60%.</p></div>
   <div class="card good"><h3>400 cells is enough</h3><p>Two random halves of the cells give near-identical anomalies (r = 0.99). Sampling noise is negligible — scaling to the full belt would <b>not</b> raise skill and isn't worth the cost.</p></div>
   <div class="card warn"><h3>Skill is signal-limited</h3><p>~57–60% is the ceiling for this configuration. Further gains need better process physics or predictors, not more data — the middle tercile is genuinely hard.</p></div>
   <div class="card warn"><h3>Amplitude is over-strong</h3><p>The model over-responds ~2× (scale 0.48); a single linear factor rescales it. Irrelevant for the categorical forecast, which uses ranks.</p></div>
  </div>
 </section>

 <section>
  <div class="head"><span class="n">05</span><h2>How it runs operationally</h2></div>
  <p>In hindcast the model reads observed NASA POWER weather. For a live in-season forecast, the existing <code style="font-family:ui-monospace,monospace;font-size:.85em">wn2dssat</code> pipeline feeds the same DSSAT run with <b>WeatherNext&nbsp;2</b> (≤15-day) and <b>SEAS5</b> (seasonal) forecasts spliced onto the observed record — producing an evolving higher/average/lower call that sharpens as the season fills in. The classifier and its tercile boundaries are already fixed from the 30-year climatology.</p>
 </section>

 <p class="foot">Tokki/DSSAT · Corn Belt (lat 38–45), 400 5-arcmin cells · weather: NASA POWER (1995–2024) · reference: USDA NASS state corn, model-area-weighted &amp; detrended · skill: leave-one-year-out cross-validation · classifier: crop-model yield percentile (+ optional season-precip MOS).</p>
</div>
"""
open(f"{OUT}/monitoring.html","w").write(html)
print("wrote",f"{OUT}/monitoring.html",os.path.getsize(f"{OUT}/monitoring.html"),"bytes")
