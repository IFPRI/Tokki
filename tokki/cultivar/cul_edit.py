#!/usr/bin/env python3
"""Edit coefficients in a DSSAT .CUL file by column position (fixed-width safe).

    python -m tokki.cultivar.cul_edit IN.CUL OUT.CUL --set "990004,990005:LFMAX*1.5" \\
        --set "990002:G3=6.2" [--set ...]

Each --set is ``VAR#[,VAR#...]:COEFF<op><value>`` with op ``=`` (replace) or ``*`` (scale).
A coefficient's field is located from the ``@VAR#`` header line of the block that holds the
cultivar: labels are right-aligned, so a field ends where its label ends and starts after the
previous label. The new value is written right-aligned in the same width, with the decimals of
the old value (or fewer if it would not fit). Line endings and every other byte are preserved.
Prints old -> new for each change and fails if a VAR# or coefficient is not found.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path


def fields(header: str) -> dict[str, tuple[int, int]]:
    """label -> (start, end) column span from a CUL header line."""
    spans, prev = {}, 0
    for m in re.finditer(r"\S+", header):
        label = m.group().rstrip(".")
        spans[label] = (prev, m.end())
        prev = m.end()
    return spans


def fmt(v: float, old: str, width: int) -> str:
    dec = len(old.split(".")[1]) if "." in old else 0
    for d in range(dec, -1, -1):
        s = f"{v:.{d}f}"
        if d == 0 and "." in old:
            s += "."
        if len(s) <= width - 1 or (len(s) <= width and d == 0):
            return s.rjust(width)
    raise ValueError(f"{v} does not fit in {width} columns")


def edit(lines: list[str], var_ids: list[str], coeff: str, op: str, val: float) -> list[str]:
    hdr, done = None, set()
    for i, line in enumerate(lines):
        if line.startswith("@VAR"):
            hdr = fields(line.rstrip("\r\n"))
            continue
        vid = line[:6]
        if vid in var_ids and hdr is not None:
            if coeff not in hdr:
                raise KeyError(f"{coeff} not in header for {vid}")
            a, b = hdr[coeff]
            old = line[a:b]
            new_v = val if op == "=" else float(old) * val
            new = fmt(new_v, old.strip(), b - a)
            lines[i] = line[:a] + new + line[b:]
            print(f"  {vid} {line[7:23].strip():16s} {coeff}: {old.strip()} -> {new.strip()}")
            done.add(vid)
    missing = set(var_ids) - done
    if missing:
        raise KeyError(f"VAR# not found: {sorted(missing)}")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("src")
    ap.add_argument("dst")
    ap.add_argument("--set", action="append", required=True, dest="sets")
    a = ap.parse_args(argv)
    text = Path(a.src).read_bytes().decode("latin-1")
    lines = text.splitlines(keepends=True)
    for s in a.sets:
        m = re.fullmatch(r"([\w,]+):(\w+)([=*])([-\d.]+)", s)
        if not m:
            raise SystemExit(f"bad --set {s!r}")
        ids, coeff, op, val = m.group(1).split(","), m.group(2), m.group(3), float(m.group(4))
        lines = edit(lines, ids, coeff, op, val)
    Path(a.dst).parent.mkdir(parents=True, exist_ok=True)
    Path(a.dst).write_bytes("".join(lines).encode("latin-1"))
    print("wrote", a.dst)


if __name__ == "__main__":
    main()
