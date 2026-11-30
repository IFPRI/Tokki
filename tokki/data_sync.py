"""Version generated model data on a Hugging Face bucket, pinned from git.

Generated inputs (.SOL, unit-information tables, cell-*.csv, spam-cells-*.csv) and
weather sets are too large for git. They live in data/<iso3>/ locally and on a
Hugging Face bucket remotely. A small manifest, countries/<iso3>/data-manifest.json,
IS tracked in git: it lists every file with its size and sha256, so each commit
records exactly which data it expects.

    python -m tokki.data_sync status usa                # local files vs manifest
    python -m tokki.data_sync manifest usa              # rewrite manifest from data/usa/inputs
    python -m tokki.data_sync manifest usa --weather 1995-2025_usa-mzsb   # + a weather set
    python -m tokki.data_sync push usa [--dry-run]      # upload what the manifest lists
    python -m tokki.data_sync pull usa [--weather SET]  # download + verify against manifest

Bucket layout:
    <bucket>/<iso3>/inputs/<file>
    <bucket>/<iso3>/weather/<set>.zip        one zip per weather set (tens of thousands
                                             of small .WTH files)

The default bucket (CGIAR/tokki-data, formerly feedcomposer/tokki) is PUBLIC. Countries whose data is not
cleared for publication must set `data.bucket` to a private bucket in their
country.yml, or push is refused. raw/, docs/ and cache/ are never synced.
Requires the `hf` CLI (pip install -e '.[hf]') and `hf auth login` for push.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

import yaml

from tokki import paths

DEFAULT_BUCKET = "CGIAR/tokki-data"
PUBLIC_BUCKETS = {"CGIAR/tokki-data", "feedcomposer/tokki"}
INPUT_PATTERNS = ("*.SOL", "*.jsonl", "*.csv")


def country_settings(iso3: str) -> dict:
    f = paths.country_dir(iso3) / "country.yml"
    cfg = yaml.safe_load(f.read_text()) if f.is_file() else {}
    return (cfg or {}).get("data", {}) or {}


def bucket_for(iso3: str) -> tuple[str, bool]:
    """(bucket, publish_ok). publish_ok must be set explicitly for a public bucket."""
    s = country_settings(iso3)
    bucket = s.get("bucket", DEFAULT_BUCKET)
    ok = bucket not in PUBLIC_BUCKETS or bool(s.get("public", False))
    return bucket, ok


def manifest_path(iso3: str) -> Path:
    return paths.country_dir(iso3) / "data-manifest.json"


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def input_files(iso3: str) -> list[Path]:
    d = paths.inputs(iso3)
    out = set()
    for pat in INPUT_PATTERNS:
        out.update(p for p in d.glob(pat) if p.is_file())
    return sorted(out)


def zip_weather(iso3: str, wset: str, dest: Path) -> Path:
    """Deterministic zip of a weather set (sorted names, fixed timestamps) so its
    sha256 is stable across re-zips of identical files."""
    src = paths.weather(iso3, wset)
    if not src.is_dir():
        raise SystemExit(f"weather set not found: {src}")
    z = dest / f"{wset}.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(src.glob("*.WTH")):
            info = zipfile.ZipInfo(f"{wset}/{f.name}", date_time=(2000, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, f.read_bytes())
    return z


def cmd_manifest(a):
    m = {"iso3": a.iso3, "bucket": bucket_for(a.iso3)[0], "inputs": {}, "weather": {}}
    old = json.loads(manifest_path(a.iso3).read_text()) if manifest_path(a.iso3).is_file() else {}
    for p in input_files(a.iso3):
        m["inputs"][p.name] = {"size": p.stat().st_size, "sha256": sha256(p)}
        print(f"  inputs/{p.name}")
    m["weather"] = dict(old.get("weather", {}))
    for wset in a.weather or []:
        with tempfile.TemporaryDirectory() as t:
            print(f"  zipping weather/{wset} ...", flush=True)
            z = zip_weather(a.iso3, wset, Path(t))
            n = len(list(paths.weather(a.iso3, wset).glob("*.WTH")))
            m["weather"][wset] = {"files": n, "zip_size": z.stat().st_size, "zip_sha256": sha256(z)}
    manifest_path(a.iso3).write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")
    print(f"wrote {manifest_path(a.iso3)}")


def load_manifest(iso3: str) -> dict:
    f = manifest_path(iso3)
    if not f.is_file():
        raise SystemExit(f"no manifest: {f} (run: python -m tokki.data_sync manifest {iso3})")
    return json.loads(f.read_text())


def cmd_status(a):
    m = load_manifest(a.iso3)
    bad = 0
    for name, meta in m["inputs"].items():
        p = paths.inputs(a.iso3) / name
        if not p.is_file():
            state = "MISSING"
        elif p.stat().st_size != meta["size"] or (a.verify and sha256(p) != meta["sha256"]):
            state = "DIFFERS"
        else:
            state = "ok" if a.verify else "ok (size)"
        bad += state not in ("ok", "ok (size)")
        print(f"  {state:10} inputs/{name}")
    for wset, meta in m.get("weather", {}).items():
        d = paths.weather(a.iso3, wset)
        n = len(list(d.glob("*.WTH"))) if d.is_dir() else 0
        state = "ok" if n == meta["files"] else ("MISSING" if n == 0 else f"{n}/{meta['files']} files")
        bad += state != "ok"
        print(f"  {state:10} weather/{wset}")
    untracked = {p.name for p in input_files(a.iso3)} - set(m["inputs"])
    for u in sorted(untracked):
        print(f"  {'untracked':10} inputs/{u}")
    sys.exit(1 if bad else 0)


def hf(*args, dry=False):
    cmd = ["hf", *args]
    print("  $", " ".join(cmd))
    if not dry:
        subprocess.run(cmd, check=True)


def cmd_push(a):
    bucket, ok = bucket_for(a.iso3)
    if not ok:
        raise SystemExit(
            f"refusing to push {a.iso3} to public bucket {bucket}. If this country's data is "
            f"cleared for publication, set `data: {{public: true}}` in countries/{a.iso3}/country.yml; "
            f"otherwise set `data: {{bucket: <private bucket>}}`.")
    m = load_manifest(a.iso3)
    for name, meta in m["inputs"].items():
        p = paths.inputs(a.iso3) / name
        if sha256(p) != meta["sha256"]:
            raise SystemExit(f"{p} does not match the manifest; re-run `manifest` first")
        hf("buckets", "cp", str(p), f"hf://buckets/{bucket}/{a.iso3}/inputs/{name}", dry=a.dry_run)
    for wset, meta in m.get("weather", {}).items():
        if a.weather and wset not in a.weather:
            continue
        with tempfile.TemporaryDirectory() as t:
            z = zip_weather(a.iso3, wset, Path(t))
            if sha256(z) != meta["zip_sha256"]:
                raise SystemExit(f"weather/{wset} does not match the manifest; re-run `manifest`")
            hf("buckets", "cp", str(z), f"hf://buckets/{bucket}/{a.iso3}/weather/{wset}.zip", dry=a.dry_run)


def cmd_pull(a):
    m = load_manifest(a.iso3)
    bucket = m.get("bucket", DEFAULT_BUCKET)
    dest = paths.inputs(a.iso3)
    dest.mkdir(parents=True, exist_ok=True)
    for name, meta in m["inputs"].items():
        p = dest / name
        if p.is_file() and p.stat().st_size == meta["size"] and sha256(p) == meta["sha256"]:
            print(f"  ok        inputs/{name}")
            continue
        hf("buckets", "cp", f"hf://buckets/{bucket}/{a.iso3}/inputs/{name}", str(p), dry=a.dry_run)
        if not a.dry_run and sha256(p) != meta["sha256"]:
            raise SystemExit(f"checksum mismatch after download: {p}")
    for wset in a.weather or []:
        meta = m.get("weather", {}).get(wset)
        if meta is None:
            raise SystemExit(f"weather set {wset} is not in the manifest")
        wdir = paths.weather(a.iso3)
        wdir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=wdir) as t:
            z = Path(t) / f"{wset}.zip"
            hf("buckets", "cp", f"hf://buckets/{bucket}/{a.iso3}/weather/{wset}.zip", str(z), dry=a.dry_run)
            if a.dry_run:
                continue
            if sha256(z) != meta["zip_sha256"]:
                raise SystemExit(f"checksum mismatch: {z}")
            with zipfile.ZipFile(z) as zf:
                zf.extractall(wdir)
        print(f"  extracted weather/{wset}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in [("manifest", cmd_manifest), ("status", cmd_status), ("push", cmd_push), ("pull", cmd_pull)]:
        s = sub.add_parser(name)
        s.add_argument("iso3")
        s.add_argument("--weather", action="append", help="weather set name (repeatable)")
        if name in ("push", "pull"):
            s.add_argument("--dry-run", action="store_true")
        if name == "status":
            s.add_argument("--verify", action="store_true", help="check sha256, not just size")
        s.set_defaults(fn=fn)
    a = ap.parse_args(argv)
    a.iso3 = a.iso3.lower()
    a.fn(a)


if __name__ == "__main__":
    main()
