"""CLI: wn2dssat --config config.yaml  (or python -m tokki.weather.weathernext)"""
from __future__ import annotations

import argparse
import sys

from .config import load_config


def main(argv=None) -> int:
    p = argparse.ArgumentParser(
        prog="wn2dssat",
        description="Build DSSAT .WTH files from WeatherNext 2 (BigQuery).")
    p.add_argument("--config", "-c", default="config.yaml", help="path to config YAML")
    p.add_argument("--check-auth", action="store_true",
                   help="run a BigQuery smoke test and exit")
    args = p.parse_args(argv)

    from . import auth, pipeline  # deferred so --help works without the SDK

    cfg = load_config(args.config)
    client = auth.get_client(
        project=cfg.bigquery.get("project"),
        location=cfg.bigquery.get("location", "US"))

    if args.check_auth:
        auth.smoke_test(client)
        print("auth OK")
        return 0

    results = pipeline.run(client, cfg)
    print(f"\nWrote {len(results)} weather file(s):")
    for r in results:
        seam = f", seam={r['seam']}" if r["seam"] else ""
        warn = f"  [WARN {r['incomplete_days']} partial day(s)]" if r["incomplete_days"] else ""
        seasonal = f", {r['seasonal_days']}d C3S-seasonal" if r.get("seasonal_days") else ""
        srad = f", SRAD: {r['srad_power_days']} POWER/{r['srad_estimated_days']} est"
        if r.get("seasonal_days"):
            srad += f"/{r['seasonal_days']} C3S"
        print(f"  {r['site']:>16}: {r['file']}  "
              f"({r['days']} d, {r['first']}..{r['last']}{seam}{seasonal}{srad}){warn}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
