#!/usr/bin/env python3
"""Build a DSSAT .SOL library for a set of grid cells from ISRIC SoilGrids v2.

    # regenerate the exact US.SOL line format from US.SOL's own numbers
    python -m tokki.soil.build_sol --selftest

    # build Brazil
    python -m tokki.soil.build_sol --input data/bra/inputs/unit-information-brazil-core.jsonl \
        --prefix BR --country BRA --out data/bra/inputs/BR.SOL

Needs rasterio (and network access to files.isric.org); it is not part of the
routine prep pipeline.

METHOD
------
Layers are DSSAT-mapped one-to-one onto the six SoilGrids depth intervals
(0-5, 5-15, 15-30, 30-60, 60-100, 100-200 cm), matching how US.SOL is laid out.
Texture, bulk density, organic carbon, pH, CEC and total N come straight from
SoilGrids; the hydraulic terms (SLLL, SDUL, SSAT, SSKS) are derived with
Saxton & Rawls (2006) -- see tokki/soil/soil_pedotransfer.py for why that is the same
basis US.SOL was built on.

SAMPLING. A 5-arcmin cell is about 9 km across, so it holds roughly 85 pixels of
SoilGrids' 1 km aggregated product. Rather than take the single pixel under the
cell centre, the value reported for a cell is the mean over a --window x --window
block of pixels centred on it. For a gridded crop model that is the more
representative choice -- the model wants a value typical of the cell, not of its
centre point -- but it does smooth away within-cell variation, so a cell
straddling, say, a floodplain and an upland reports neither.

The 1 km aggregated product is used by default rather than the native 250 m VRT.
At this cell size the extra resolution is averaged away regardless, and the 250 m
VRT is tiled into thousands of files, so reading a Brazil-sized window from it
over HTTP takes hours against minutes for the single aggregated GeoTIFF. Pass
--native to use the 250 m layers instead.
"""
import argparse
import json
import os
import sys

from tokki import paths
from tokki.soil import soil_pedotransfer as ptf

SG_NATIVE = "https://files.isric.org/soilgrids/latest/data"              # 250 m, tiled VRT
SG_AGG = "https://files.isric.org/soilgrids/latest/data_aggregated/1000m"  # 1 km, single GeoTIFF
DEPTHS = ["0-5cm", "5-15cm", "15-30cm", "30-60cm", "60-100cm", "100-200cm"]
SLB = [5, 15, 30, 60, 100, 200]          # DSSAT layer bottom depths (cm)
SLMH = ["A", "A", "AB", "BA", "B", "BC"]  # horizon labels, as in US.SOL
SRGF = [1.00, 0.85, 0.70, 0.50, 0.38, 0.05]  # root growth factor by layer

# SoilGrids property -> divisor taking the stored integer to the unit DSSAT wants.
PROPS = {
    "clay":     10.0,    # g/kg      -> %
    "silt":     10.0,    # g/kg      -> %
    "sand":     10.0,    # g/kg      -> %
    "bdod":    100.0,    # cg/cm3    -> kg/dm3   (SBDM)
    "soc":     100.0,    # dg/kg     -> %        (SLOC)
    "phh2o":    10.0,    # pH*10     -> pH       (SLHW)
    "cec":      10.0,    # mmol(c)/kg-> cmol/kg  (SCEC)
    "nitrogen": 1000.0,  # cg/kg     -> %        (SLNI)
}

# USDA texture classes, abbreviated as US.SOL writes them (<=9 characters).
def texture_class(sand, silt, clay):
    if clay >= 40 and silt < 40 and sand <= 45:            return "CLAY"
    if clay >= 40 and silt >= 40:                          return "SiltClay"
    if clay >= 35 and sand >= 45:                          return "SandyClay"
    if 27 <= clay < 40 and 20 <= sand <= 45:               return "ClayLoam"
    if 27 <= clay < 40 and sand < 20:                      return "SiltClayL"
    if 20 <= clay < 35 and silt < 28 and sand > 45:        return "SandClayL"
    if silt >= 80 and clay < 12:                           return "Silt"
    if silt >= 50 and (clay < 27 or (clay < 12 and silt < 80)): return "SiltLoam"
    if 7 <= clay < 27 and 28 <= silt < 50 and sand <= 52:  return "Loam"
    if sand >= 85 and (silt + 1.5 * clay) < 15:            return "Sand"
    if sand >= 70 and (silt + 1.5 * clay) >= 15 and (silt + 2 * clay) < 30:
        return "LoamySand"
    return "SandyLoam"


def profile_text(soil_id, country, lat, lon, depth_cm, layers, scs="HC_GEN0011",
                 source="ISRIC soilgrids + HC27"):
    """Render one profile. DSSAT's soil reader is fixed-column: every width here
    is load-bearing, and a field that overflows silently shifts the ones after
    it (DSSAT then fails with error 5010)."""
    top = layers[0]
    tex = texture_class(top["sand"], top["silt"], top["clay"])
    out = [f"*{soil_id:<10}{'':4}{country:<3}{tex:>12}{depth_cm:>6}    {source}",
           "@SITE        COUNTRY          LAT     LONG SCS Family",
           f" -99              {country[:2]:<2}{lat:>13.3f}{lon:>9.3f}{'':5}{scs}",
           "@ SCOM  SALB  SLU1  SLDR  SLRO  SLNF  SLPF  SMHB  SMPX  SMKE",
           f"{'BK':>6}{0.10:6.2f}{6.00:6.2f}{0.50:6.2f}{75.00:6.2f}{1.00:6.2f}"
           f"{1.00:6.2f}{'SA001':>6}{'SA001':>6}{'SA001':>6}",
           "@  SLB  SLMH  SLLL  SDUL  SSAT  SRGF  SSKS  SBDM  SLOC  SLCL  SLSI"
           "  SLCF  SLNI  SLHW  SLHB  SCEC  SADC"]
    for i, L in enumerate(layers):
        out.append(
            f"{SLB[i]:6d} {SLMH[i]:<5}{L['slll']:6.3f}{L['sdul']:6.3f}{L['ssat']:6.3f}"
            f"{SRGF[i]:6.2f}{L['ssks']:6.2f}{L['bdod']:6.2f}{L['soc']:6.2f}"
            f"{L['clay']:6.2f}{L['silt']:6.2f}{-99.0:6.1f}{L['nitrogen']:6.2f}"
            f"{L['phh2o']:6.2f}{-99.0:6.1f}{L['cec']:6.1f}{-99.0:6.1f}")
    return "\n".join(out) + "\n"


def selftest(us_sol=None, n=50):
    """Re-render real US profiles from their own stored numbers and byte-compare,
    proving the column layout above matches what DSSAT already reads."""
    us_sol = us_sol or paths.inputs("usa") / "US.SOL"
    blocks, cur = [], []
    with open(us_sol, errors="replace") as f:
        for line in f:
            line = line.rstrip("\n")
            if line.startswith("*US"):
                if cur:
                    blocks.append(cur)
                    if len(blocks) >= n:
                        break
                cur = [line]
            elif cur:
                cur.append(line)
    bad = 0
    for b in blocks:
        b = [l for l in b if l.strip()]
        head = b[0]
        soil_id, country, depth = head[1:11].strip(), head[15:18], int(head[30:36])
        site = b[2].split()
        lat, lon = float(site[-3]), float(site[-2])
        scs = site[-1]
        layers = []
        for l in b[6:12]:
            t = l.split()
            layers.append(dict(slll=float(t[2]), sdul=float(t[3]), ssat=float(t[4]),
                               ssks=float(t[6]), bdod=float(t[7]), soc=float(t[8]),
                               clay=float(t[9]), silt=float(t[10]),
                               sand=100 - float(t[9]) - float(t[10]),
                               nitrogen=float(t[12]), phh2o=float(t[13]),
                               cec=float(t[15])))
        got = profile_text(soil_id, country, lat, lon, depth, layers, scs).rstrip("\n").split("\n")
        exp = b[:12]
        for g, e in zip(got, exp):
            if g.rstrip() != e.rstrip():
                bad += 1
                print("MISMATCH\n  expected: " + repr(e) + "\n  got     : " + repr(g))
                break
    print(f"selftest: {len(blocks)} profiles, {bad} mismatched")
    return bad


def build(args):
    import numpy as np
    import rasterio
    from rasterio.warp import transform as warp_transform
    from rasterio.windows import from_bounds

    cells = []
    for line in open(args.input):
        line = line.strip()
        if line:
            r = json.loads(line)
            cells.append((r["cell5m"], r["x"], r["y"], r["soilRootingDepth"]))
    print(f"{len(cells)} cells from {args.input}")

    os.environ.setdefault("GDAL_HTTP_MAX_RETRY", "5")
    os.environ.setdefault("GDAL_HTTP_RETRY_DELAY", "3")
    os.environ.setdefault("CPL_VSIL_CURL_ALLOWED_EXTENSIONS", ".vrt,.tif")

    lons = [c[1] for c in cells]
    lats = [c[2] for c in cells]

    data = {}          # (prop, depth) -> 1-D array of per-cell values
    px = py = None
    half = max(0, args.window // 2)
    for prop, div in PROPS.items():
        for depth in DEPTHS:
            url = (f"/vsicurl/{SG_NATIVE}/{prop}/{prop}_{depth}_mean.vrt" if args.native
                   else f"/vsicurl/{SG_AGG}/{prop}/{prop}_{depth}_mean_1000.tif")
            with rasterio.open(url) as src:
                if px is None:
                    px, py = warp_transform("EPSG:4326", src.crs, lons, lats)
                    px, py = np.array(px), np.array(py)
                pad = abs(src.transform.a) * (half + 2)
                win = from_bounds(px.min() - pad, py.min() - pad,
                                  px.max() + pad, py.max() + pad,
                                  src.transform).round_offsets().round_lengths()
                arr = src.read(1, window=win, masked=True).astype("float32").filled(np.nan)
                tr = src.window_transform(win)
                cols = np.clip(((px - tr.c) / tr.a).astype(int), 0, arr.shape[1] - 1)
                rows = np.clip(((py - tr.f) / tr.e).astype(int), 0, arr.shape[0] - 1)
                if half:
                    # Mean over the block centred on each cell, ignoring NaN so a
                    # coastal cell still gets a value from its land pixels.
                    pad_a = np.pad(arr, half, mode="edge")
                    stack = np.empty((args.window * args.window, len(cols)), "float32")
                    k = 0
                    for dr in range(args.window):
                        for dc in range(args.window):
                            stack[k] = pad_a[rows + dr, cols + dc]
                            k += 1
                    with np.errstate(invalid="ignore"):
                        vals = np.nanmean(stack, axis=0)
                else:
                    vals = arr[rows, cols]
                data[(prop, depth)] = vals.astype(float) / div
            n_ok = int(np.isfinite(data[(prop, depth)]).sum())
            print(f"  {prop:9s} {depth:9s} {n_ok}/{len(cells)} valid", flush=True)

    written = skipped = 0
    with open(args.out, "w") as f:
        f.write(f"*SOILS: {args.country} 5-arcmin profiles, "
                f"ISRIC SoilGrids v2 + Saxton & Rawls (2006)\n\n")
        for i, (c5, x, y, rdepth) in enumerate(cells):
            layers, ok = [], True
            for depth in DEPTHS:
                g = {p: data[(p, depth)][i] for p in PROPS}
                if not all(np.isfinite(v) for v in g.values()):
                    ok = False
                    break
                clay, silt = g["clay"], g["silt"]
                sand = max(0.0, 100.0 - clay - silt)
                slll, sdul, ssat, ssks = ptf.hydraulic(sand, clay, g["soc"])
                layers.append(dict(slll=slll, sdul=sdul, ssat=ssat, ssks=ssks,
                                   bdod=g["bdod"], soc=g["soc"], clay=clay, silt=silt,
                                   sand=sand, nitrogen=g["nitrogen"],
                                   phh2o=g["phh2o"], cec=g["cec"]))
            if not ok:
                skipped += 1
                continue
            f.write(profile_text(f"{args.prefix}{c5:08d}", args.country, y, x,
                                 rdepth, layers) + "\n")
            written += 1
    print(f"wrote {args.out}: {written} profiles ({skipped} skipped for missing data)")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--input")
    ap.add_argument("--prefix", default="BR", help="2-letter soilProfileId prefix")
    ap.add_argument("--country", default="BRA")
    ap.add_argument("--out")
    ap.add_argument("--native", action="store_true",
                    help="read the native 250 m VRT instead of the 1 km aggregate")
    ap.add_argument("--window", type=int, default=9,
                    help="side, in pixels, of the mean filter centred on each cell "
                         "(9 x 1 km ~ the 9 km width of a 5-arcmin cell)")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(1 if selftest() else 0)
    if not (args.input and args.out):
        sys.exit("--input and --out are required (or use --selftest)")
    build(args)


if __name__ == "__main__":
    main()
