"""Agro-ecological zone of every cell in a unit-information table, from the cell's own weather.

    python -m tokki.units.zones <iso3> <table> <weather_dir> [<weather_dir> ...] [--years 1995-2024]

Writes data/<iso3>/inputs/zones-<table>.csv: cell5m, zone, thermal, moisture, lgp, tmean_coldest,
tmean_annual, p_annual, pet_annual, p01..p12 (mean monthly rain, mm). Cells are read from the first
weather directory holding <cell5m>.WTH.

Classes follow the GAEZ / HarvestChoice AEZ scheme (thermal regime x length of growing period):
  thermal   TRP  every month's mean temperature >= 18 C
            SUB  coldest month 5-18 C
            TMP  coldest month < 5 C
  moisture  A  LGP < 70 d   SA  70-179 d   SH  180-269 d   H  >= 270 d
  zone      e.g. TRP-SH (tropical subhumid)

Differences from GAEZ/HarvestChoice, by design (no external layer; same weather the model uses):
- Temperatures are the cell's actual ones, not corrected to sea level, so tropical highlands fall
  in SUB or TMP rather than a separate highland class.
- LGP comes from a daily water balance on the 1995-2024 daily climatology (15-day smoothed):
  a day counts when mean temperature >= 5 C and rain >= half of reference ET, or while a 100 mm
  soil store filled in wetter days lasts (FAO LGP definition). Reference ET is Hargreaves-Samani
  in its radiation form, 0.0135 (T + 17.8) Rs, with Rs (MJ/m2/d) / 2.45 in mm.
"""
from __future__ import annotations

import argparse
import json
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

from tokki import paths

STORE_MM = 100.0


def thermal_class(t_coldest: float) -> str:
    return "TRP" if t_coldest >= 18 else "SUB" if t_coldest >= 5 else "TMP"


def moisture_class(lgp: float) -> str:
    return "A" if lgp < 70 else "SA" if lgp < 180 else "SH" if lgp < 270 else "H"


def lgp_days(p: np.ndarray, pet: np.ndarray, t: np.ndarray) -> int:
    """Growing-period days in a 365-day climatological year (third pass of a spun-up bucket)."""
    s = 0.0
    n = 0
    for rep in range(3):
        for i in range(365):
            if p[i] >= pet[i]:
                s = min(STORE_MM, s + p[i] - pet[i])
            else:
                s = max(0.0, s - (pet[i] - p[i]))
            if rep == 2 and t[i] >= 5 and (p[i] >= 0.5 * pet[i] or s > 0):
                n += 1
    return n


def cell_zone(path: str, y0: int, y1: int) -> dict:
    d = pd.read_csv(path, sep=r"\s+", skiprows=4, names=["D", "S", "TX", "TN", "R"])
    d = d[(d.D // 1000 >= y0) & (d.D // 1000 <= y1)]
    doy = (d.D % 1000).clip(upper=365)
    t = (d.TX + d.TN) / 2
    pet = 0.0135 * (t + 17.8) * d.S / 2.45
    clim = pd.DataFrame({"t": t, "p": d.R, "pet": pet, "doy": doy}).groupby("doy").mean()
    clim = clim.reindex(range(1, 366)).interpolate(limit_direction="both")
    sm = lambda x: pd.Series(np.concatenate([x[-7:], x, x[:7]])).rolling(15, center=True).mean().values[7:-7]
    p, e, tt = sm(clim.p.values), sm(clim.pet.values), sm(clim.t.values)
    month = pd.to_datetime(d.D.astype(str), format="%Y%j").dt.month.values
    years = y1 - y0 + 1
    mon_t = pd.Series(t.values).groupby(month).mean()
    mon_p = pd.Series(d.R.values).groupby(month).sum() / years
    lgp = lgp_days(p, e, tt)
    th, mo = thermal_class(mon_t.min()), moisture_class(lgp)
    out = {"zone": f"{th}-{mo}", "thermal": th, "moisture": mo, "lgp": lgp,
           "tmean_coldest": round(float(mon_t.min()), 1), "tmean_annual": round(float(t.mean()), 1),
           "p_annual": round(float(mon_p.sum())), "pet_annual": round(float(e.sum()))}
    out.update({f"p{m:02d}": round(float(mon_p.get(m, 0.0)), 1) for m in range(1, 13)})
    return out


def _work(a):
    cell, dirs, y0, y1 = a
    for w in dirs:
        f = os.path.join(w, f"{cell}.WTH")
        if os.path.exists(f):
            return {"cell5m": cell, **cell_zone(f, y0, y1)}
    return {"cell5m": cell, "zone": None}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("iso3")
    ap.add_argument("table")
    ap.add_argument("weather_dirs", nargs="+", help="relative to the data root, or absolute")
    ap.add_argument("--years", default="1995-2024")
    ap.add_argument("--workers", type=int, default=32)
    a = ap.parse_args()
    y0, y1 = map(int, a.years.split("-"))
    dirs = [d if os.path.isabs(d) else str(paths.DATA / d) for d in a.weather_dirs]
    src = paths.DATA / a.iso3 / "inputs" / f"{a.table}.jsonl"
    cells = sorted({json.loads(l)["cell5m"] for l in open(src) if l.strip()})
    with ProcessPoolExecutor(max_workers=min(a.workers, 48)) as ex:
        rows = list(ex.map(_work, [(c, dirs, y0, y1) for c in cells], chunksize=16))
    df = pd.DataFrame(rows)
    out = paths.DATA / a.iso3 / "inputs" / f"zones-{a.table}.csv"
    df.to_csv(out, index=False)
    miss = df.zone.isna().sum()
    print(f"{len(df)} cells -> {out}" + (f" ({miss} without weather)" if miss else ""))
    print(df.zone.value_counts().to_string())


if __name__ == "__main__":
    main()
