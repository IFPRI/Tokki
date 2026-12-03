#!/usr/bin/env python3
"""Argentine observed maize and soybean yields from MAGyP Estimaciones Agrícolas, per department.

    python countries/arg/analysis/obs_magyp.py [--csv DATA/arg/raw/obs/estimaciones-agricolas-*.csv]

Source (public, CC BY 4.0): datos.magyp.gob.ar dataset "estimaciones-agricolas". Download the
CSV into DATA/arg/raw/obs/ first. Writes DATA/arg/raw/obs/obs_arg_dept.parquet in the shared
observed-yield schema (see tokki.analysis.obs).

Campaign "2022/2023" (anio 2022) is sown in 2022 and harvested in 2023: harvest_year = anio + 1.
Slots: SB (soja 1ra), SB2 (soja 2da), SB_ALL (soja total), MZ_ALL (maíz: early and late maize
are not separated at department level). Rows with department id "xx000" are province totals for
provinces without a department breakdown; they keep admin_id = "xx000".
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pandas as pd

from tokki import paths

SLOT = {"maíz": "MZ_ALL", "soja 1ra": "SB", "soja 2da": "SB2", "soja total": "SB_ALL"}
MOISTURE = {"MZ_ALL": 0.145, "SB": 0.135, "SB2": 0.135, "SB_ALL": 0.135}   # Argentine trade standard


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--csv", default=None)
    a = ap.parse_args(argv)
    obs_dir = paths.DATA / "arg" / "raw" / "obs"
    csv = Path(a.csv) if a.csv else sorted(obs_dir.glob("estimaciones-agricolas-*.csv"))[-1]
    d = pd.read_csv(csv, dtype={"provincia_id": str, "departamento_id": str})
    d = d[d.cultivo.isin(SLOT)].copy()
    d["slot"] = d.cultivo.map(SLOT)
    d["crop"] = d.slot.str[:2]
    d["harvest_year"] = d.anio.astype(int) + 1
    d = d.rename(columns={"departamento_id": "admin_id", "departamento": "admin_name",
                          "provincia_id": "admin1_id", "superficie_cosechada_ha": "area_harv_ha",
                          "produccion_tm": "prod_t", "rendimiento_kgxha": "yield_rep_kg_ha"})
    d = d[(d.area_harv_ha > 0) & (d.prod_t > 0)].copy()
    d["iso3"] = "ARG"
    d["moisture"] = d.slot.map(MOISTURE)
    d["obs_kg_ha_dry"] = 1000 * d.prod_t / d.area_harv_ha * (1 - d.moisture)
    cols = ["iso3", "admin1_id", "admin_id", "admin_name", "crop", "slot", "harvest_year",
            "area_harv_ha", "prod_t", "yield_rep_kg_ha", "moisture", "obs_kg_ha_dry"]
    out = obs_dir / "obs_arg_dept.parquet"
    d[cols].sort_values(["slot", "harvest_year", "admin_id"]).to_parquet(out, index=False)
    print(f"{csv.name} -> {out}: {len(d):,} rows")
    print(d.groupby("slot").harvest_year.agg(["min", "max", "count"]))


if __name__ == "__main__":
    main()
