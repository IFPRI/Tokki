"""Named modelling regions, read from countries/<iso3>/regions.yml.

A region is a country plus a list of first-level administrative units (US state
postal codes, Brazilian UF codes). `tokki.units.subset_region` turns a region into
`data/<iso3>/inputs/unit-information-<region>.jsonl`; `tokki.units.assign_region`
builds the cell -> ADM1 lookup the subsetting reads.

Region names are unique across countries. Each region that is actually run has a
matching countries/<iso3>/configs/<region>.yml.
"""
from __future__ import annotations

import yaml

from tokki import paths


def load_all() -> dict[str, dict]:
    """{region name: {iso3, country (ISO2), soil_file, adm1, description}}."""
    out: dict[str, dict] = {}
    for f in sorted((paths.REPO / "countries").glob("*/regions.yml")):
        spec = yaml.safe_load(f.read_text()) or {}
        iso3 = f.parent.name
        for name, r in (spec.get("regions") or {}).items():
            if name in out:
                raise SystemExit(f"region {name!r} defined twice ({out[name]['iso3']}, {iso3})")
            out[name] = {"iso3": iso3, "country": spec["country"],
                         "soil_file": spec.get("soil_file"), **r}
    return out


REGIONS = load_all()


def get(name: str) -> dict:
    """Return the region definition, with a helpful error listing valid names."""
    try:
        return REGIONS[name]
    except KeyError:
        raise SystemExit(
            f"unknown region {name!r}; known regions: {', '.join(sorted(REGIONS))}"
        ) from None
