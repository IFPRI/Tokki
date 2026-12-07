"""Rebuild engine/static/CO2048.csv (atmospheric CO2, ppm) from the NOAA Mauna Loa monthly record.

    python -m tokki.weather.co2_table <co2_mm_mlo.csv> [--to 2050] [--trend-years 10]

Input: https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.csv (NOAA GML, public domain).
Output columns: YEAR, DOY (mid-month), CO2. Observed months are copied; later months up to --to
repeat the last observed year's seasonal cycle plus the mean annual growth over the last
--trend-years complete years. The engine uses the annual mean of each year
(Utility.getCO2History).

The stock DSSAT CO2048 table this replaces matched the observations to 2010 but then followed a
projection 24 ppm above them by 2025.
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
from collections import defaultdict

from tokki.paths import CO2


def read_noaa_monthly(path: str) -> dict[tuple[int, int], float]:
    out = {}
    with open(path) as f:
        rows = [l for l in f if l.strip() and not l.startswith("#")]
    for r in csv.DictReader(rows):
        v = float(r["average"])
        if v > 0:  # -99.99 = missing
            out[(int(r["year"]), int(r["month"]))] = v
    return out


def build(obs: dict[tuple[int, int], float], to_year: int, trend_years: int) -> list[tuple[int, int, float]]:
    by_year = defaultdict(dict)
    for (y, m), v in obs.items():
        by_year[y][m] = v
    complete = sorted(y for y, ms in by_year.items() if len(ms) == 12)
    last_full = complete[-1]
    first = last_full - trend_years
    mean = lambda y: sum(by_year[y].values()) / 12
    growth = (mean(last_full) - mean(first)) / trend_years
    last_obs = max(obs)

    rows = []
    for y in range(min(by_year), to_year + 1):
        for m in range(1, 13):
            if (y, m) in obs:
                v = obs[(y, m)]
            elif (y, m) > last_obs:
                v = by_year[last_full][m] + growth * (y - last_full)
            else:
                continue  # gap before the end of the record (1958, 1964)
            doy = (dt.date(y, m, 15) - dt.date(y, 1, 1)).days + 1
            rows.append((y, doy, round(v, 2)))
    print(f"observed to {last_obs[0]}-{last_obs[1]:02d}; growth {growth:.2f} ppm/yr "
          f"({first}-{last_full}); projected to {to_year}")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("noaa_csv")
    ap.add_argument("--to", type=int, default=2050)
    ap.add_argument("--trend-years", type=int, default=10)
    ap.add_argument("--out", default=str(CO2))
    a = ap.parse_args()
    rows = build(read_noaa_monthly(a.noaa_csv), a.to, a.trend_years)
    with open(a.out, "w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["YEAR", "DOY", "CO2"])
        for y, d, v in rows:
            w.writerow([y, f"{d:03d}", f"{v:.2f}"])
    print(f"wrote {len(rows)} rows to {a.out}")


if __name__ == "__main__":
    main()
