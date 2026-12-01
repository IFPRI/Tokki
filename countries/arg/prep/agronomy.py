"""Argentina maize/soybean agronomy for tokki.units.build_units.

WHAT THIS IS
------------
First-pass, literature- and calendar-derived defaults per province, in the style
of countries/bra/prep/br_agronomy.py. Argentina has no open, gridded management
survey. The sources that would firm these up are the Bolsa de Cereales de
Buenos Aires (BCBA) Panorama Agricola Semanal and campaign reports (sowing
progress, early/late maize and first/second soybean shares by zone), the
Ministerio de Agricultura's Estimaciones Agricolas, INTA regional guides, and
Fertilizar AC for nutrient use. Every number here is a rounded judgement within
those sources' published ranges, not a measured provincial mean.

CROP SLOTS
----------
MZ   early-sown maize (maiz temprano), sown Sep-Oct in the Pampas
MZ2  late-sown maize (maiz tardio), sown Dec-Jan. Note: in Brazil MZ2 means
     safrinha after soybean; here it is a late first crop, often after a fallow
     or wheat. The engine treats both as "a second maize season in the cell".
SB   first soybean (soja de primera), sown Oct-Nov (Dec in the north)
SB2  second soybean (soja de segunda), sown straight after the wheat harvest

MapSPAM reports one maize and one soybean area per cell, so each is split with a
provincial share (LATE_MAIZE_SHARE, SECOND_SOY_SHARE). Both shares are uniform
within a province and fixed in time, which misrepresents the 1995-2025
hindcast's early years: late maize was a minor practice before ~2010 and is now
more than half of national maize area.

SOWING DATES AND THE 1-JANUARY LIMIT
------------------------------------
The engine scans for a sowing date within +/-30 d of the median (+/-20 d for MZ2
and SB2) and only inside the sowing year (docs/conventions.md). Late maize in
the north (NOA/NEA) and second soybean in southern Buenos Aires are sown in late
December or January in reality; their medians are capped at DOY 345 so the scan
window stays inside the year. That biases those slots about 1-3 weeks early.
"""

COUNTRY = "AR"
SPAM_CELLS = "spam-cells-arg.csv"
ROOTING_DEPTH_CM = 200   # SoilGrids-for-DSSAT profiles are all 200 cm; placeholder

# MapSPAM ADM1_NAME -> ISO 3166-2:AR subdivision letter
ADM1 = {
    "Buenos Aires": "B", "Catamarca": "K", "Chaco": "H", "Chubut": "U",
    "Ciudad De Buenos Aires": "C", "Cordoba": "X", "Corrientes": "W",
    "Entre Rios": "E", "Formosa": "P", "Jujuy": "Y", "La Pampa": "L",
    "La Rioja": "F", "Mendoza": "M", "Misiones": "N", "Neuquen": "Q",
    "Rio Negro": "R", "Salta": "A", "San Juan": "J", "San Luis": "D",
    "Santa Cruz": "Z", "Santa Fe": "S", "Santiago Del Estero": "G",
    "Tierra Del Fuego": "V", "Tucuman": "T",
}

PAMPAS = {"B", "X", "S", "E", "L", "D"}
NORTH = {"G", "H", "A", "T", "K", "Y", "P", "W", "N"}   # NOA + NEA

# Fraction of a province's maize area sown late (BCBA zone estimates, recent
# campaigns, rounded). In the north nearly all maize is late.
LATE_MAIZE_SHARE = {"B": 0.40, "X": 0.65, "S": 0.45, "E": 0.45, "L": 0.60, "D": 0.70}
LATE_MAIZE_SHARE.update({p: 0.90 for p in NORTH})

# Fraction of a province's soybean area that is second soybean after wheat
# (BCBA; national ~30%). Low in the north, where little wheat is grown.
SECOND_SOY_SHARE = {"B": 0.35, "X": 0.25, "S": 0.35, "E": 0.40, "L": 0.25, "D": 0.10}
SECOND_SOY_SHARE.update({p: 0.10 for p in NORTH})

# Median sowing DOY per slot.
PLANTING_DOY = {
    #     MZ   MZ2  SB   SB2
    "B": (280, 345, 315, 345),   # Oct 7; Dec 11; Nov 11; Dec 11 (capped)
    "X": (275, 345, 310, 340),
    "S": (268, 345, 310, 340),
    "E": (265, 345, 310, 340),
    "L": (285, 345, 315, 345),
    "D": (290, 345, 315, 345),
}
PLANTING_DOY.update({p: (300, 345, 340, 335) for p in NORTH})   # north: Dec-Jan reality

# kg N/ha: act = representative applied (Fertilizar AC: maize ~60-90, rising);
# rec = agronomic recommendation for the yield level (INTA). Soybean: 0 (inoculated).
NITROGEN = {"MZ": (80.0, 140.0), "MZ2": (60.0, 110.0), "SB": (0.0, 0.0), "SB2": (0.0, 0.0)}

# plants/m2. Early maize ~75k/ha in the Pampas, late maize thinner; the north
# thinner still. Second soybean is sown denser in narrower rows.
DENSITY = {"MZ": 7.5, "MZ2": 6.0, "SB": 30.0, "SB2": 35.0}
DENSITY_NORTH = {"MZ": 5.5, "MZ2": 5.5, "SB": 28.0, "SB2": 30.0}

# Soybean maturity group by province (INTA/ASA recommendations: III-IV in
# southern Buenos Aires, IV-V in the core, VI-VIII in the north). A latitude
# formula (46 - |lat|)/2 overshoots in the core, so this table is used instead.
SOY_MG = {"B": 4, "X": 5, "S": 5, "E": 5, "L": 4, "D": 4,
          "G": 7, "H": 7, "A": 7, "T": 7, "K": 7, "Y": 7, "P": 8, "W": 7, "N": 7}

SOY_CUL = {mg: (f"99000{mg}", f"M GROUP   {mg}") for mg in range(1, 10)}
MAIZE_CUL = {"LONG": ("990001", "LONG SEASON"), "MEDIUM": ("990002", "MEDIUM SEASON"),
             "SHORT": ("990003", "SHORT SEASON")}

# *** LIMITATION ***  The generic "M GROUP n" and "<length> SEASON" cultivars are
# temperate (US-derived) parameterisations carrying the US calibration. They have
# not been tested against Argentine trials; do not report absolute yields before
# calibrating against provincial statistics.


def slots(prov):
    out = ["MZ", "MZ2", "SB", "SB2"]
    return out


def area(prov, slot, row):
    mz, sb = float(row["mz_area_ha"]), float(row["sb_area_ha"])
    lm = LATE_MAIZE_SHARE.get(prov, 0.5)
    ss = SECOND_SOY_SHARE.get(prov, 0.1)
    return {"MZ": mz * (1 - lm), "MZ2": mz * lm, "SB": sb * (1 - ss), "SB2": sb * ss}[slot]


def water(prov, slot, row):
    return row["sb_water"] if slot.startswith("SB") else row["mz_water"]


def _doy(prov, slot):
    t = PLANTING_DOY.get(prov, (290, 345, 320, 340))
    return t[("MZ", "MZ2", "SB", "SB2").index(slot)]


def management(prov, slot, water, x, y):
    if slot.startswith("SB"):
        cul = SOY_CUL[SOY_MG.get(prov, 5)]
    else:
        # Early maize: long-season hybrids north of 36 S, medium in the south
        # (southern Buenos Aires, La Pampa); late maize has a shorter season left.
        cyc = "MEDIUM" if (slot == "MZ2" or y < -36.0) else "LONG"
        cul = MAIZE_CUL[cyc]
    dens = (DENSITY_NORTH if prov in NORTH else DENSITY)[slot]
    act, rec = NITROGEN[slot]
    return {"plantingDate": _doy(prov, slot), "nFertRateAct": act, "nFertRateRec": rec,
            "plantingDensity": dens, "cultivar": {"code": cul[0], "name": cul[1]}}
