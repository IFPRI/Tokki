"""Brazil agronomy for tokki.units.build_units (adapter over br_agronomy.py).

All values and their sources live in br_agronomy.py; this file only maps them
onto the builder's interface. MapSPAM's single maize area is split into first
crop (MZ) and safrinha (MZ2) with the state's MZ2_SHARE.
"""
import br_agronomy as agro

COUNTRY = "BR"
SPAM_CELLS = "spam-cells-bra.csv"
ADM1 = agro.SPAM_ADM1_TO_UF
ROOTING_DEPTH_CM = agro.DEFAULT_ROOTING_DEPTH_CM


def slots(uf):
    return agro.slots_for(uf)


def area(uf, slot, row):
    if slot == "SB":
        return float(row["sb_area_ha"])
    share = agro.MZ2_SHARE[uf]
    mz = float(row["mz_area_ha"])
    return mz * share if slot == "MZ2" else mz * (1.0 - share)


def water(uf, slot, row):
    # Safrinha follows the same field, hence the same water regime, as the maize
    # the cell reports; soybean has its own.
    return row["sb_water"] if slot == "SB" else row["mz_water"]


def management(uf, slot, water, x, y):
    code, name = agro.cultivar_for(uf, slot)
    return {
        "plantingDate": agro.PLANTING_DOY[uf][slot],
        "nFertRateAct": agro.NITROGEN[slot]["act"],
        "nFertRateRec": agro.NITROGEN[slot]["rec"],
        "plantingDensity": agro.DENSITY[uf][slot],
        "cultivar": {"code": code, "name": name},
    }
