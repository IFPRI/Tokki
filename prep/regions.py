#!/usr/bin/env python3
"""Named modelling regions — the single place where geographic scope is defined.

A region is a country plus a list of first-level administrative units (US state
postal codes, Brazilian UF codes). `prep/subset_region.py` turns a region into a
`unit-information-<region>.jsonl`; `prep/assign_region.py` builds the cell -> ADM1
lookup the subsetting reads.

Keep the keys here in step with the `config.yml.<region>` files in the repo root:
each region that is actually run has a matching config naming its input table,
weather directory and soil file.
"""

REGIONS = {
    # ------------------------------------------------------------------ USA --
    "cornbelt": {
        "country": "US",
        "soil_file": "US.SOL",
        "adm1": ["IA", "IL", "IN", "OH", "MO", "NE", "MN"],
        "description": (
            "Core US Corn Belt. The seven states that make up the Corn Belt on the "
            "narrowest common delineation: the four 'I' states plus Missouri, "
            "Nebraska and Minnesota. 14,954 cells in MapSPAM 2020 V2r2, holding "
            "63.5% of US maize and 58.6% of US soybean area in ~32% of the CONUS "
            "grid cells."
        ),
    },
    # ---------------------------------------------------------------- Brazil --
    "brazil-core": {
        "country": "BR",
        "soil_file": "BR.SOL",
        # Center-West (MT, GO, MS) + South (PR, RS): the five largest producing
        # states. Roughly three quarters of Brazilian soybean area and the bulk of
        # the safrinha maize crop.
        "adm1": ["MT", "PR", "RS", "GO", "MS"],
        "description": (
            "Brazil's five largest maize/soybean states: Mato Grosso, Parana, "
            "Rio Grande do Sul, Goias and Mato Grosso do Sul. Excludes MATOPIBA "
            "and the Southeast. 19,678 cells in MapSPAM 2020 V2r2, holding roughly "
            "three quarters of Brazilian soybean area and most of the safrinha "
            "maize crop."
        ),
    },
}


def get(name):
    """Return the region definition, with a helpful error listing valid names."""
    try:
        return REGIONS[name]
    except KeyError:
        raise SystemExit(
            f"unknown region {name!r}; known regions: {', '.join(sorted(REGIONS))}"
        ) from None
