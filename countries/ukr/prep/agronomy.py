"""Ukraine wheat agronomy for tokki.units.build_units.

First-pass, literature-derived defaults by agro-climatic zone, in the style of
countries/bra/prep/br_agronomy.py. Sources that would firm them up: the State
Statistics Service of Ukraine (sown area and fertiliser use by oblast), the
Institute of Plant Production / Ministry of Agrarian Policy sowing
recommendations, and USDA FAS/IPAD Ukraine crop calendars. Values are rounded
judgements within those ranges.

One slot, WH: all wheat is modelled as winter wheat (user decision, 2026-11-30).
Spring wheat is a few percent of Ukrainian wheat area and is not represented.
Winter wheat is sown Sep-Oct and harvested in July, so the season crosses
1 January: it is labelled by sowing year, and the weather must run one year past
the last sowing year (docs/conventions.md).

Zones: Polissia and the west (sown earliest, wettest), the Forest-Steppe centre,
and the Steppe south and east (sown latest, after the late-summer dry spell).
MapSPAM's ADM1 units are used as given, including Krym.

Cultivar: NEWTON (DSSAT IB0488, ecotype USWH01), a US hard red winter wheat with
a strong vernalisation requirement. It is the closest continental winter type in
the stock WHCER048.CUL. NOT calibrated for Ukraine.
"""

COUNTRY = "UA"
SPAM_CELLS = "spam-cells-ukr-wh.csv"
ROOTING_DEPTH_CM = 200   # SoilGrids-for-DSSAT profiles are all 200 cm; placeholder

# MapSPAM ADM1_NAME -> ISO 3166-2:UA code
ADM1 = {
    "Vinnyts'ka": "05", "Volyns'ka": "07", "Luhans'ka": "09", "Dnipropetrovs'ka": "12",
    "Donets'ka": "14", "Zhytomyrs'ka": "18", "Zakarpats'ka": "21", "Zaporiz'ka": "23",
    "Ivano-frankivs'ka": "26", "Kyyiv": "30", "Kyyivs'ka": "32", "Kirovohrads'ka": "35",
    "Sevastopol'": "40", "Krym": "43", "L'vivs'ka": "46", "Mykolayivs'ka": "48",
    "Odes'ka": "51", "Poltavs'ka": "53", "Rivnens'ka": "56", "Sums'ka": "59",
    "Ternopil's'ka": "61", "Kharkivs'ka": "63", "Khersons'ka": "65",
    "Khmel'nyts'ka": "68", "Cherkas'ka": "71", "Chernihivs'ka": "74",
    "Chernivets'ka": "77",
}

POLISSIA_WEST = {"07", "56", "18", "74", "59", "32", "30", "46", "21", "26", "61", "68", "77"}
FOREST_STEPPE = {"05", "71", "53", "63", "35"}
STEPPE = {"51", "48", "65", "23", "12", "14", "09", "43", "40"}

PLANTING_DOY = {"polissia_west": 263, "forest_steppe": 268, "steppe": 278}  # Sep 20 / 25 / Oct 5
NITROGEN = {"polissia_west": (90.0, 130.0), "forest_steppe": (90.0, 130.0), "steppe": (60.0, 100.0)}
DENSITY = {"polissia_west": 380.0, "forest_steppe": 380.0, "steppe": 330.0}  # plants/m2
CULTIVAR = {"code": "IB0488", "name": "NEWTON"}


def zone(oblast):
    if oblast in POLISSIA_WEST:
        return "polissia_west"
    if oblast in FOREST_STEPPE:
        return "forest_steppe"
    return "steppe"


def slots(oblast):
    return ["WH"]


def area(oblast, slot, row):
    return float(row["wh_area_ha"])


def water(oblast, slot, row):
    return row["wh_water"]


def management(oblast, slot, water, x, y):
    z = zone(oblast)
    act, rec = NITROGEN[z]
    return {"plantingDate": PLANTING_DOY[z], "nFertRateAct": act, "nFertRateRec": rec,
            "plantingDensity": DENSITY[z], "cultivar": dict(CULTIVAR)}
