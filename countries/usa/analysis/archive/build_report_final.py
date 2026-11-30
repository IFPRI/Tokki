#!/usr/bin/env python3
"""Rebuild report.html as the full v1->v5 calibration story (same file path -> same artifact URL)."""
import os, base64
from tokki import paths  # migrated: paths via tokki.paths
BASE=str(paths.runs("usa") / "legacy" / "analysis"); OUT=f"{BASE}/out"
def b64(p):
    with open(p,"rb") as f: return "data:image/png;base64,"+base64.b64encode(f.read()).decode()
IMG={n:b64(f"{BASE}/out_v5/figs/{n}.png") for n in ["scatter_county","timeseries_national","bias_map_county"]}

# calibration journey (county pooled): (run, note, corn bias%, corn rrmse, soy bias%, soy rrmse)
JOURNEY=[
 ("v1","single cultivar everywhere","-21","35","+24","77"),
 ("v2","latitude maturity zones, generic cultivars","-47","56","+74","81"),
 ("v3","+ maize grain coeffs (G2/G3) restored","-5","36","+71","77"),
 ("v4","+ soybean LFMAX 1.0→0.6 (uniform)","-5","36","+20","35"),
 ("v5","+ soybean LFMAX graduated by MG","-5","36","+2","24"),
]
MG=[("MG0","0.45","+24","−12"),("MG1","0.55","+8","−1"),("MG2","0.60","−2","−2"),
    ("MG3","0.60","+2","+2"),("MG4","0.40","+40","−4"),("MG5","0.40","+34","−10"),
    ("MG6","0.55","+7","−3"),("MG7","0.40","+56","+10")]

jrows="".join(
 f'<tr{" class=chk" if r[0]=="v5" else ""}><td class="run">{r[0]}</td><td class="note">{r[1]}</td>'
 f'<td class="num {"good" if abs(int(r[2]))<=5 else "bad" if abs(int(r[2]))>=20 else "mid"}">{r[2]}%</td><td class="num sub">{r[3]}%</td>'
 f'<td class="num {"good" if abs(int(r[4]))<=5 else "bad" if abs(int(r[4]))>=20 else "mid"}">{r[4]}%</td><td class="num sub">{r[5]}%</td></tr>'
 for r in JOURNEY)
mgrows="".join(
 f'<tr><td>{m[0]}</td><td class="num">{m[1]}</td><td class="num sub">{m[2]}%</td>'
 f'<td class="num {"good" if abs(int(m[3].replace(chr(8722),"-")))<=5 else "mid"}">{m[3]}%</td></tr>' for m in MG)

html=f"""<style>
:root{{--bg:#f7f6f1;--surface:#fff;--surface2:#f1efe6;--ink:#1c1e18;--muted:#6b6f63;--border:#e4e1d5;
 --accent:#8a6d1f;--good:#2f7d46;--mid:#b8860b;--bad:#b2432f;--sim:#7a3b8f;--obs:#2e7d46;
 --shadow:0 1px 2px rgba(30,30,20,.05),0 4px 18px rgba(30,30,20,.05);}}
@media(prefers-color-scheme:dark){{:root{{--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;--ink:#eae8dd;
 --muted:#9a9d8e;--border:#2e3225;--accent:#d8b45a;--good:#5aa873;--mid:#d9a13e;--bad:#d1694f;--sim:#b07cc4;--obs:#5aa873;}}}}
:root[data-theme=dark]{{--bg:#14160f;--surface:#1c1f17;--surface2:#22261c;--ink:#eae8dd;--muted:#9a9d8e;
 --border:#2e3225;--accent:#d8b45a;--good:#5aa873;--mid:#d9a13e;--bad:#d1694f;--sim:#b07cc4;--obs:#5aa873;}}
:root[data-theme=light]{{--bg:#f7f6f1;--surface:#fff;--surface2:#f1efe6;--ink:#1c1e18;--muted:#6b6f63;
 --border:#e4e1d5;--accent:#8a6d1f;--good:#2f7d46;--mid:#b8860b;--bad:#b2432f;--sim:#7a3b8f;--obs:#2e7d46;}}
*{{box-sizing:border-box}}body{{margin:0}}
.wrap{{max-width:1040px;margin:0 auto;padding:56px 28px 96px;font-family:Georgia,serif;color:var(--ink);
 background:var(--bg);line-height:1.62;font-size:17px}}
.sans{{font-family:ui-sans-serif,system-ui,sans-serif}}
.eyebrow{{font-family:ui-sans-serif,system-ui,sans-serif;text-transform:uppercase;letter-spacing:.13em;
 font-size:12px;font-weight:650;color:var(--accent);margin:0 0 10px}}
h1{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:760;font-size:38px;line-height:1.1;
 letter-spacing:-.02em;margin:.1em 0 .35em;text-wrap:balance}}
h2{{font-family:ui-sans-serif,system-ui,sans-serif;font-weight:720;font-size:22px;letter-spacing:-.01em;margin:0 0 4px}}
.lede{{font-size:19px;color:var(--muted);margin:0;max-width:66ch}}
.meta{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);display:flex;gap:18px;flex-wrap:wrap;margin-top:18px}}
.meta b{{color:var(--ink)}}
section{{margin-top:50px}}
.head{{display:flex;align-items:baseline;gap:14px;border-bottom:1px solid var(--border);padding-bottom:10px;margin-bottom:20px}}
.head .n{{font-family:ui-monospace,monospace;font-size:13px;color:var(--accent);font-weight:600}}
p{{margin:0 0 16px;max-width:68ch}}
.stats{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-top:28px}}
.stat{{background:var(--surface);border:1px solid var(--border);border-radius:12px;padding:18px;box-shadow:var(--shadow)}}
.stat .k{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:11.5px;text-transform:uppercase;letter-spacing:.08em;color:var(--muted);margin-bottom:8px;font-weight:600}}
.stat .v{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:30px;font-weight:740;letter-spacing:-.02em;font-variant-numeric:tabular-nums;line-height:1}}
.stat .s{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted);margin-top:6px}}
.v.good{{color:var(--good)}}
@media(max-width:720px){{.stats{{grid-template-columns:repeat(2,1fr)}}h1{{font-size:30px}}}}
.twrap{{overflow-x:auto;border:1px solid var(--border);border-radius:12px;box-shadow:var(--shadow)}}
table{{border-collapse:collapse;width:100%;font-family:ui-sans-serif,system-ui,sans-serif;font-size:13.5px;background:var(--surface)}}
caption{{caption-side:top;text-align:left;font-size:13px;color:var(--muted);padding:12px 16px 10px;font-weight:560}}
th,td{{padding:9px 14px;text-align:left;border-bottom:1px solid var(--border);white-space:nowrap}}
thead th{{font-size:11px;text-transform:uppercase;letter-spacing:.05em;color:var(--muted);font-weight:650;background:var(--surface2)}}
td.num,th.num{{text-align:right;font-variant-numeric:tabular-nums}}
td.run{{font-family:ui-monospace,monospace;font-weight:600}}
td.note{{color:var(--muted);white-space:normal;min-width:180px}}
td.sub{{color:var(--muted);font-size:12px}}
.num.good{{color:var(--good);font-weight:600}}.num.mid{{color:var(--mid)}}.num.bad{{color:var(--bad)}}
tr.chk td{{background:var(--surface2);font-weight:600;border-top:2px solid var(--border)}}
figure{{margin:0 0 8px}}
figure img{{width:100%;height:auto;border:1px solid var(--border);border-radius:10px;background:var(--surface)}}
figcaption{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:13px;color:var(--muted);margin-top:10px;max-width:74ch}}
figcaption b{{color:var(--ink)}}
.cards{{display:grid;grid-template-columns:1fr 1fr;gap:14px}}
.card{{background:var(--surface);border:1px solid var(--border);border-left:3px solid var(--accent);border-radius:10px;padding:16px 18px;box-shadow:var(--shadow)}}
.card.done{{border-left-color:var(--good)}}.card.open{{border-left-color:var(--mid)}}
.card h3{{font-family:ui-sans-serif,system-ui,sans-serif;font-size:15px;margin:0 0 6px;font-weight:670}}
.card p{{font-size:14px;margin:0;font-family:ui-sans-serif,system-ui,sans-serif;color:var(--muted);line-height:1.55}}
@media(max-width:720px){{.cards{{grid-template-columns:1fr}}}}
.grid2{{display:grid;grid-template-columns:1.4fr 1fr;gap:20px;align-items:start}}
@media(max-width:720px){{.grid2{{grid-template-columns:1fr}}}}
.foot{{margin-top:56px;padding-top:20px;border-top:1px solid var(--border);font-family:ui-sans-serif,system-ui,sans-serif;font-size:12.5px;color:var(--muted)}}
</style>
<div class="wrap">
 <p class="eyebrow">Tokki · DSSAT yield calibration</p>
 <h1>Calibrating corn &amp; soybean to USDA NASS, 2021–2025</h1>
 <p class="lede">A five-step calibration of 5-arcmin DSSAT yields against county statistics — from a single cultivar run everywhere to latitude-resolved, coefficient-calibrated maturity classes.</p>
 <div class="meta"><span><b>47,663</b> pixels → <b>~3,000</b> counties</span><span><b>12,629</b> county-year pairs</span><span>area-weighted · dry-matter basis</span></div>

 <div class="stats">
  <div class="stat"><div class="k">Corn bias (final)</div><div class="v good">−5%</div><div class="s">from −21% → −47% → −5%</div></div>
  <div class="stat"><div class="k">Soybean bias (final)</div><div class="v good">+2%</div><div class="s">from +24% → +74% → +2%</div></div>
  <div class="stat"><div class="k">Soybean RRMSE</div><div class="v good">24%</div><div class="s">was 77–81% mid-calibration</div></div>
  <div class="stat"><div class="k">Soybean R²</div><div class="v">0.18</div><div class="s">spatial skill, up from 0.00</div></div>
 </div>

 <section>
  <div class="head"><span class="n">01</span><h2>The calibration journey</h2></div>
  <p>Two root problems surfaced in sequence. First, a single cultivar was run at every latitude — fine for phenology in one zone, wrong everywhere else. Fixing that (latitude-matched maturity classes) exposed the second: the generic maturity cultivars aren't yield-calibrated. Each step below targets one cause; v5 is the converged result.</p>
  <div class="twrap"><table>
   <caption>County-pooled bias and RRMSE vs NASS (kg/ha, dry matter). Green ≤±5%, amber intermediate, red ≥±20%.</caption>
   <thead><tr><th>Run</th><th>Change</th><th class="num">Corn bias</th><th class="num">RRMSE</th><th class="num">Soy bias</th><th class="num">RRMSE</th></tr></thead>
   <tbody>{jrows}</tbody>
  </table></div>
 </section>

 <section>
  <div class="head"><span class="n">02</span><h2>Two crops, two different levers</h2></div>
  <p>The asymmetry is structural. <b>CERES-Maize is sink-limited</b> — yield is capped by kernel number × weight (G2×G3) — so restoring realistic grain coefficients from a real hybrid set the ceiling and corn snapped to −5%. <b>CROPGRO-Soybean is source-limited</b> — it keeps filling seed while assimilate lasts — so it tracked rainfed <em>potential</em> (~+70%). Lowering leaf photosynthesis (LFMAX) pulled it down to attainable levels; making that cut <em>graduated by maturity group</em> matched the observed latitude gradient and even recovered spatial skill.</p>
 </section>

 <section>
  <div class="head"><span class="n">03</span><h2>Final agreement</h2></div>
  <figure><img alt="Simulated vs observed county yields, corn and soybean, final calibration" src="{IMG['scatter_county']}"/>
   <figcaption><b>Fig 1.</b> v5 simulated vs. observed county yields. Corn sits on the 1:1 line (unbiased, still scattered). Soybean is now a tilted cloud along 1:1 — the flat over-predicted band of earlier runs is gone.</figcaption></figure>
 </section>

 <section>
  <div class="head"><span class="n">04</span><h2>National trend &amp; spatial bias</h2></div>
  <figure><img alt="National area-weighted yield time series" src="{IMG['timeseries_national']}"/>
   <figcaption><b>Fig 2.</b> National area-weighted yields track NASS closely for both crops across all five years.</figcaption></figure>
  <div style="height:14px"></div>
  <figure><img alt="County mean bias maps, corn and soybean" src="{IMG['bias_map_county']}"/>
   <figcaption><b>Fig 3.</b> v5 mean bias by county. Residual structure remains: corn slightly over in the eastern belt / under in the western Plains; soybean near-zero across the belt.</figcaption></figure>
 </section>

 <section>
  <div class="head"><span class="n">05</span><h2>Soybean LFMAX by maturity group</h2></div>
  <div class="grid2">
   <div><p>LFMAX was cut per maturity group so the correction landed where the over-prediction actually was — the mid-South (MG4/5/7) and far north (MG0), leaving the well-behaved core belt (MG2/3) untouched. All groups now fall within ±12%.</p>
   <p class="sans" style="font-size:13.5px;color:var(--muted)">MG7 is floored at 0.40 (its fit value was lower) because it covers few, deep-South counties often under double-crop management the runs don't represent.</p></div>
   <div class="twrap"><table>
    <caption>Soybean LFMAX &amp; bias by MG</caption>
    <thead><tr><th>MG</th><th class="num">LFMAX</th><th class="num">was</th><th class="num">v5</th></tr></thead>
    <tbody>{mgrows}</tbody>
   </table></div>
  </div>
 </section>

 <section>
  <div class="head"><span class="n">06</span><h2>Status &amp; the remaining frontier</h2></div>
  <div class="cards">
   <div class="card done"><h3>Level calibration — done</h3><p>Corn −5%, soybean +2% nationally, with realistic latitude gradients. Further coefficient tuning would over-fit county aggregates.</p></div>
   <div class="card done"><h3>Maturity &amp; failures — fixed</h3><p>Zero failed soybean runs (was 13%); the old north/south bias flip is gone; yields respond to latitude.</p></div>
   <div class="card open"><h3>County spatial skill</h3><p>R² is 0.06 (corn) / 0.18 (soy). Levels are right but fine-grained county variation isn't captured — an inputs problem (soils, planting dates, sub-county management), not cultivar coefficients.</p></div>
   <div class="card open"><h3>Regional residuals</h3><p>Corn over-predicts in the eastern belt, under in the western Plains (irrigation?). Deep-South soybean (MG7) stays mildly high under double-crop systems.</p></div>
  </div>
 </section>

 <p class="foot">Tokki/DSSAT 5-arcmin, 2021–2025 · reference USDA NASS QuickStats (survey) · boundaries US Census 2024 · yields compared on a dry-matter basis · calibration: MZCER048 G2/G3 restored, SBGRO048 LFMAX graduated by maturity group.</p>
</div>
"""
with open(f"{OUT}/report.html","w") as f: f.write(html)
print("wrote", f"{OUT}/report.html", os.path.getsize(f"{OUT}/report.html"),"bytes")
