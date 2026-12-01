"""Australia wheat agronomy for tokki.units.build_units.

First-pass, literature-derived defaults per state, in the style of
countries/bra/prep/br_agronomy.py. Sources that would firm them up: GRDC
GrowNotes (regional sowing guides, N management), ABARES Australian Crop Report
(area by state), state DPI sowing guides, and the ABS Agricultural Commodities
survey (fertiliser use). The numbers below are rounded judgements within those
sources' ranges, not measured state means.

One slot, WH: spring-habit wheat sown on the autumn break (late April-June) and
harvested Oct-Dec of the same year, so the season does not cross 1 January.
The engine scans +/-30 d around the median for the first sowing rain (WH onset
rule: >= 20 mm over 10 days, Tmin >= 0 C), which suits autumn-break sowing.

Cultivar: Yecora Rojo (DSSAT AW0071, ecotype AZWH18), a low-vernalisation,
moderately photoperiod-sensitive spring wheat. Chosen on 2026-11-30 by running
the three smoke cells (WA 28.8 S, NSW 29.7 S, VIC 35.9 S, sown 2015-2017) with
each stock spring line and comparing anthesis with the GRDC norm (Sep; early Oct
in the southern Mallee):
  Hartog 990015 (the stock Australian line; P1V 20, P1D 94): anthesis late Oct-Nov,
      and in WA not until the following year (vernalisation unmet in a warm winter)
  Manitou IB1500: anthesis Jul 30-Aug 17, too early
  TAMU112 TX0001: no anthesis
  Yecora Rojo AW0071: anthesis Sep 3-23, 108-130 days after sowing  <- used
It is a stand-in for Australian germplasm, not a match. NOT calibrated.
"""

COUNTRY = "AU"
SPAM_CELLS = "spam-cells-aus-wh.csv"
ROOTING_DEPTH_CM = 200   # SoilGrids-for-DSSAT profiles are all 200 cm; placeholder.
# Australian cropping soils often have hostile subsoils (sodicity, salinity,
# boron, acidity) that cap effective rooting well short of 200 cm. This placeholder
# overstates plant-available water; refine from ASRIS/APSoil before drawing
# drought conclusions.

ADM1 = {  # MapSPAM ADM1_NAME -> ISO 3166-2:AU code
    "New South Wales": "NSW", "Victoria": "VIC", "Queensland": "QLD",
    "South Australia": "SA", "Western Australia": "WA", "Tasmania": "TAS",
    "Northern Territory": "NT", "Australian Capital Territory": "ACT",
}

# Median sowing DOY (GRDC regional windows, centre of main sowing).
PLANTING_DOY = {"WA": 135, "SA": 135, "VIC": 140, "NSW": 140, "QLD": 150, "TAS": 130,
                "NT": 150, "ACT": 140}
# kg N/ha: act = typical applied in-season + at sowing; rec = for a decile-5 season.
NITROGEN = {"WA": (40.0, 60.0), "SA": (40.0, 60.0), "VIC": (50.0, 80.0),
            "NSW": (50.0, 80.0), "QLD": (40.0, 70.0), "TAS": (80.0, 120.0),
            "NT": (40.0, 60.0), "ACT": (50.0, 80.0)}
# Established plants/m2 (GRDC targets: ~100-150; lower in the low-rainfall west).
DENSITY = {"WA": 120.0, "SA": 130.0, "VIC": 150.0, "NSW": 130.0, "QLD": 100.0,
           "TAS": 180.0, "NT": 100.0, "ACT": 130.0}
CULTIVAR = {"code": "AW0071", "name": "Yecora_Rojo"}


def slots(state):
    return ["WH"]


def area(state, slot, row):
    return float(row["wh_area_ha"])


def water(state, slot, row):
    return row["wh_water"]


def management(state, slot, water, x, y):
    act, rec = NITROGEN[state]
    if water == "I":
        rec = rec + 40.0   # irrigated wheat (Murrumbidgee, Goulburn) carries more N
    return {"plantingDate": PLANTING_DOY[state], "nFertRateAct": act, "nFertRateRec": rec,
            "plantingDensity": DENSITY[state], "cultivar": dict(CULTIVAR)}
