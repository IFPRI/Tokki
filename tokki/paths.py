"""Single source of truth for where things live. Never hard-code ~/... paths elsewhere.

    REPO   the git checkout                ($TOKKI_HOME, else this file's repo)
    DATA   the data tree (not in git)      ($TOKKI_DATA, else REPO/data)
    RUNS   run output folders (not in git) ($TOKKI_RUNS, else REPO/runs)

Data tree layout:
    DATA/dssat/                     stock DSSAT 4.8 + DSCSM048.EXE
    DATA/global/                    cross-country sources (MapSPAM, SoilGrids, ...)
    DATA/<iso3>/inputs/             generated model inputs (unit tables, .SOL, cell-*.csv)
    DATA/<iso3>/weather/<set>/      one .WTH per cell
    DATA/<iso3>/raw/                downloaded / received source data
    DATA/<iso3>/cache/              re-creatable download caches
"""
from __future__ import annotations

import os
from pathlib import Path


def _env(var: str, default: Path) -> Path:
    v = os.environ.get(var)
    return Path(v).expanduser().resolve() if v else default


REPO = _env("TOKKI_HOME", Path(__file__).resolve().parents[1])
DATA = _env("TOKKI_DATA", REPO / "data")
RUNS = _env("TOKKI_RUNS", REPO / "runs")

DSSAT = DATA / "dssat"
GLOBAL = DATA / "global"
ENGINE_STATIC = REPO / "engine" / "static"
SCHEMA = ENGINE_STATIC / "unit-information.schema.json"
CO2 = ENGINE_STATIC / "CO2048.csv"


def country_dir(iso3: str) -> Path:
    """Code/config folder for a country: REPO/countries/<iso3>."""
    return REPO / "countries" / iso3.lower()


def calibration(iso3: str) -> Path:
    return country_dir(iso3) / "calibration"


def inputs(iso3: str) -> Path:
    return DATA / iso3.lower() / "inputs"


def weather(iso3: str, weather_set: str | None = None) -> Path:
    p = DATA / iso3.lower() / "weather"
    return p / weather_set if weather_set else p


def raw(iso3: str) -> Path:
    return DATA / iso3.lower() / "raw"


def cache(iso3: str) -> Path:
    return DATA / iso3.lower() / "cache"


def runs(iso3: str) -> Path:
    return RUNS / iso3.lower()


def cul_dir(iso3: str = "usa") -> list[Path]:
    """Directories to search for .CUL files, highest priority first:
    the country's calibration overlay, then the US calibration, then stock DSSAT."""
    dirs = [calibration(iso3), calibration("usa"), DSSAT]
    seen, out = set(), []
    for d in dirs:
        if d not in seen and d.is_dir():
            seen.add(d)
            out.append(d)
    return out


def find_cul(filename: str, iso3: str = "usa") -> Path:
    for d in cul_dir(iso3):
        if (d / filename).is_file():
            return d / filename
    raise FileNotFoundError(f"{filename} not found in {cul_dir(iso3)}")
