"""Stamp per-entry sowing-scan settings (plantingScan) and the cell's zone into a unit-information table.

    python -m tokki.units.planting_rules <iso3> <table> [--rules countries/<iso3>/planting-rules.yml]
        [--zones data/<iso3>/inputs/zones-<table>.csv] [--out <table>-pr]

Reads the rules file and the zone layer (tokki.units.zones), and writes
data/<iso3>/inputs/<out>.jsonl: every cell gets "zone", and every crop entry matched by a rule gets
"plantingScan" (engine PlantingScanCriteria keys). Unmatched entries are left as they are, so the
config's plantingScan.<slot> or the built-in values apply. A per-entry setting wins over the config.

Rules file (first matching rule wins; omitted match keys match everything):

    rules:
      - name: cerrado-soy                    # free text, printed in the summary
        crop: [SB]                           # crop slots
        zone: [TRP-SH, TRP-SA, "TRP-*"]      # zone labels; shell-style wildcards allowed
        adm1: [MT, GO]                       # optional; needs data/<iso3>/inputs/cell-region.csv
        settings:
          preWetStartDoy: 258
          preWetRainfallMm: 80
          # climate-relative value: fraction x the cell's mean rain over the listed months
          # preWetRainfallMm: {fraction: 0.4, of: [p09, p10]}
        source: IMEA MT 2012-2025 fit (countries/bra/analysis/sowing_fit.py)

Settings depend only on the cell and the crop slot (never on water supply), so the irrigated and
rainfed entries of one slot always agree, as the engine requires.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
from collections import Counter
from pathlib import Path

import pandas as pd
import yaml

from tokki import paths

KEYS = {"tminThreshold": int, "onsetRainfallMm": int, "onsetDays": int, "drySpellMaxDays": int,
        "falseStartDays": int, "dryDayMm": float, "windowHalfDays": int, "preWetStartDoy": int,
        "preWetRainfallMm": float}


def load_rules(path: Path) -> list[dict]:
    rules = (yaml.safe_load(path.read_text()) or {}).get("rules", [])
    for i, r in enumerate(rules):
        r.setdefault("name", f"rule{i + 1}")
        bad = set(r.get("settings", {})) - set(KEYS)
        if bad:
            raise SystemExit(f"{path}: rule '{r['name']}' has unknown settings {sorted(bad)}")
        if not r.get("settings"):
            raise SystemExit(f"{path}: rule '{r['name']}' has no settings")
    return rules


def matches(rule: dict, crop: str, zone: str | None, adm1: str | None) -> bool:
    if "crop" in rule and crop not in rule["crop"]:
        return False
    if "zone" in rule and not (zone and any(fnmatch.fnmatchcase(zone, z) for z in rule["zone"])):
        return False
    if "adm1" in rule and adm1 not in rule["adm1"]:
        return False
    return True


def resolve(settings: dict, clim: pd.Series | None) -> dict:
    out = {}
    for k, v in settings.items():
        if isinstance(v, dict):
            if clim is None:
                raise SystemExit(f"{k}: a climate-relative value needs the zone layer")
            v = v["fraction"] * sum(float(clim[m]) for m in v["of"])
        out[k] = KEYS[k](round(v, 1) if KEYS[k] is float else round(v))
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("iso3")
    ap.add_argument("table")
    ap.add_argument("--rules")
    ap.add_argument("--zones")
    ap.add_argument("--out")
    a = ap.parse_args()
    inputs = paths.DATA / a.iso3 / "inputs"
    rules_path = Path(a.rules) if a.rules else paths.REPO / "countries" / a.iso3 / "planting-rules.yml"
    rules = load_rules(rules_path)
    zones_path = Path(a.zones) if a.zones else inputs / f"zones-{a.table}.csv"
    zones = pd.read_csv(zones_path).set_index("cell5m")
    reg_path = inputs / "cell-region.csv"
    adm1 = pd.read_csv(reg_path).set_index("cell5m").adm1 if reg_path.exists() else pd.Series(dtype=str)
    if any("adm1" in r for r in rules) and adm1.empty:
        raise SystemExit(f"rules use adm1 but {reg_path} does not exist")

    out_path = inputs / f"{a.out or a.table + '-pr'}.jsonl"
    hits, area = Counter(), Counter()
    with open(inputs / f"{a.table}.jsonl") as src, open(out_path, "w") as dst:
        for line in src:
            if not line.strip():
                continue
            u = json.loads(line)
            c5 = u["cell5m"]
            clim = zones.loc[c5] if c5 in zones.index else None
            zone = None if clim is None or pd.isna(clim.zone) else str(clim.zone)
            if zone:
                u["zone"] = zone
            for crop in u["crops"]:
                crop.pop("plantingScan", None)
                rule = next((r for r in rules if matches(r, crop["code"], zone, adm1.get(c5))), None)
                key = (crop["code"], rule["name"] if rule else "-")
                hits[key] += 1
                area[key] += crop["area"]
                if rule:
                    crop["plantingScan"] = resolve(rule["settings"], clim)
            dst.write(json.dumps(u, separators=(", ", ": ")) + "\n")

    print(f"wrote {out_path}")
    print(f"{'crop':5s} {'rule':28s} {'entries':>8s} {'area_Mha':>9s}")
    for (crop, name), n in sorted(hits.items()):
        print(f"{crop:5s} {name:28s} {n:8d} {area[(crop, name)] / 1e6:9.2f}")


if __name__ == "__main__":
    main()
