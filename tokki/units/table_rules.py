#!/usr/bin/env python3
"""Apply the preliminary-calibration (2026-12) management rules to a unit-information table.

    python -m tokki.units.table_rules <iso3> <table> <rule> [--out NAME]

Writes DATA/<iso3>/inputs/<out or table-rule>.jsonl; every other field is copied unchanged.
Rules (chosen during the calibration week, see docs/rda-study-area.md):

  act-n   nFertRateRec := nFertRateAct for every crop. The engine applies nFertRateRec
          (useRecommendedNitrogenFertilizerRateOverride: 1), so this runs the actual rate.
          Used for wheat (USA, AUS, UKR).
  arg     second-crop soybean (SB2) uses the "M GROUP n 2ND" lines (99000n -> 99100n), which
          the Argentina overlay defines.
  bra     main-season maize (MZ) -> IB0173 DKB 333B, safrinha (MZ2) -> EBSL06 BRS1030; in the
          Northeast (MA PI CE RN PB PE AL SE, IBGE 21-28) MZ gets N 20 kg/ha (Act and Rec) and
          3 plants/m2 (low-input systems; national-mean inputs gave +58% there).
"""
from __future__ import annotations

import argparse
import csv
import json

from tokki import paths

NE_BR = {"MA", "PI", "CE", "RN", "PB", "PE", "AL", "SE"}


def act_n(rec, cr, ctx):
    cr["nFertRateRec"] = cr["nFertRateAct"]


def arg(rec, cr, ctx):
    if cr["code"] == "SB2" and cr["cultivar"]["code"].startswith("9900"):
        g = cr["cultivar"]["code"][-1]
        cr["cultivar"] = {"code": f"99100{g}", "name": f"M GROUP {g} 2ND"}


def bra(rec, cr, ctx):
    if cr["code"] == "MZ":
        cr["cultivar"] = {"code": "IB0173", "name": "DKB 333B"}
        if ctx["adm1"].get(rec["cell5m"]) in NE_BR:
            cr.update(nFertRateAct=20.0, nFertRateRec=20.0, plantingDensity=3.0)
    elif cr["code"] == "MZ2":
        cr["cultivar"] = {"code": "EBSL06", "name": "BRS1030-SL2009"}


RULES = {"act-n": act_n, "arg": arg, "bra": bra}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("iso3")
    ap.add_argument("table")
    ap.add_argument("rule", choices=sorted(RULES))
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    inp = paths.inputs(a.iso3)
    ctx = {"adm1": {}}
    if a.rule == "bra":
        with open(inp / "cell-region.csv", newline="") as fh:
            ctx["adm1"] = {int(r["cell5m"]): r["adm1"] for r in csv.DictReader(fh)}
    out = inp / f"{a.out or a.table + '-' + a.rule}.jsonl"
    n = 0
    with open(inp / f"{a.table}.jsonl") as src, open(out, "w") as fh:
        for line in src:
            if not line.strip():
                continue
            rec = json.loads(line)
            for cr in rec["crops"]:
                RULES[a.rule](rec, cr, ctx)
            fh.write(json.dumps(rec) + "\n")
            n += 1
    print(f"wrote {out}: {n:,} cells")


if __name__ == "__main__":
    main()
