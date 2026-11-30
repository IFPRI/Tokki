#!/usr/bin/env python3
"""Draft calibrated CUL cultivars: keep each zone cultivar's phenology, restore
realistic yield coefficients from a real donor cultivar (DEKALB XL71 / Bragg).
Writes DRAFT .CUL files to DRAFT (below) and prints before/after. Does
NOT modify the live res/.csm files."""
import os, re, shutil
from tokki import paths  # migrated: paths via tokki.paths

# migrated: the original read the then-live engine res/.csm CULs (zone cultivars
# already added); now stock DSSAT, so the target lines may not all exist.
CSM = str(paths.DSSAT)
# migrated: written to a run folder so the archived drafts in
# DATA/usa/calibration-archive/drafts are never overwritten.
DRAFT = str(paths.runs("usa") / "legacy" / "calibration-drafts")
os.makedirs(DRAFT, exist_ok=True)

# crop file, donor VAR#, name-match predicate, and the coefficient index at which
# the donor's "yield tail" begins (0-based among coefficients after the ECO#).
#   soybean: coeffs = CSDL,PPSEN,EM-FL,FL-SH,FL-SD,SD-PM,FL-LF | LFMAX,... -> tail@7
#   maize:   coeffs = P1,P2,P5 | G2,G3,PHINT                              -> tail@3
JOBS = [
    dict(cul="SBGRO048.CUL", donor="IB0001",
         is_target=lambda name: bool(re.match(r"M GROUP\s+(000|00|0|10|[1-9])$", name)),
         tail_at=7, eco=re.compile(r"SB\d{4}|DFAULT")),
    dict(cul="MZCER048.CUL", donor="IB0009",
         is_target=lambda name: name in ("LONG SEASON", "MEDIUM SEASON", "SHORT SEASON"),
         tail_at=3, eco=re.compile(r"IB\d{4}|DFAULT")),
]

def coeff_starts(line, eco_re):
    """Absolute start columns of each whitespace coefficient token after the ECO#.
    Search starts past the 6-char VAR# so a VAR# like IB0009 is not mistaken for
    the ECO# (IB0001)."""
    m = eco_re.search(line, 7)
    base = m.end()
    return [base + t.start() for t in re.finditer(r"\S+", line[base:])]

for job in JOBS:
    src = f"{CSM}/{job['cul']}"
    with open(src, "r", newline="") as f:
        raw = f.readlines()               # keeps \r\n terminators

    # locate donor line and its yield-tail split column
    donor_line = next(l for l in raw if l[:6].strip() == job["donor"])
    donor_body = donor_line.rstrip("\r\n").rstrip().rstrip("*").rstrip()  # drop flag
    donor_split = coeff_starts(donor_body, job["eco"])[job["tail_at"]]
    donor_tail = donor_body[donor_split:]

    changed = []
    out = []
    for l in raw:
        code = l[:6].strip()
        name = l[7:24].strip() if len(l) > 24 else ""
        term = "\r\n" if l.endswith("\r\n") else ("\n" if l.endswith("\n") else "")
        body = l.rstrip("\r\n")
        if len(body) > 70 and job["is_target"](name):
            split = coeff_starts(body, job["eco"])[job["tail_at"]]
            newbody = body[:split] + donor_tail
            out.append(newbody + term)
            changed.append((code, name, body, newbody))
        else:
            out.append(l)

    dst = f"{DRAFT}/{job['cul']}"
    with open(dst, "w", newline="") as f:
        f.writelines(out)

    print(f"\n===== {job['cul']}  (donor {job['donor']}, {len(changed)} cultivars recalibrated) =====")
    print(f"donor yield tail restored: [{donor_tail}]")
    for code, name, before, after in changed[:3]:
        print(f"\n  {code} {name}")
        print(f"    before: {before}")
        print(f"    after : {after}")
    if len(changed) > 3:
        print(f"\n  ... and {len(changed)-3} more (all MG lines get the same yield tail).")
    print(f"  draft written: {dst}")
