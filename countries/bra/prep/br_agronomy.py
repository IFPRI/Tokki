#!/usr/bin/env python3
"""Brazilian management parameters per state and crop slot.

WHAT THIS IS, AND WHAT IT IS NOT
--------------------------------
The US table behind `unit-information.jsonl` is built almost entirely from
surveys: USDA NASS supplies planting progress, chemical use and plant
population, state by state, with a documented sample design. Brazil has no
equivalent open survey at that granularity. The values below are therefore
**literature- and calendar-derived defaults**, not measured state means, and
they carry materially more uncertainty than their US counterparts. Treat any
Brazil-vs-US comparison of absolute yield with that asymmetry in mind.

Each entry names its basis. Where a value is a judgement call within a published
range, the range is given so a reader can see the width of it. These are meant to
be replaced, not trusted indefinitely: CONAB's Calendário de Plantio e Colheita
and Séries Históricas, IBGE's PAM/Censo Agropecuário, and Embrapa's crop-specific
Tecnologias de Produção are the sources that would firm each one up.

CROP SLOTS
----------
MZ  first-crop ("verão") maize, sown in the spring rains
MZ2 second-crop ("safrinha") maize, sown after the soybean harvest
SB  soybean, the main summer crop

MapSPAM reports ONE maize area per cell covering both seasons, so the split
between MZ and MZ2 is applied afterwards from CONAB state shares (MZ2_SHARE).
This matters: nationally about three quarters of Brazil's maize area is
safrinha, and in Mato Grosso it is nearly all of it.
"""

# --- Sowing dates ----------------------------------------------------------
# Day of year at the centre of the dominant sowing window. Basis: CONAB,
# "Calendário de Plantio e Colheita de Grãos no Brasil" (3rd ed., 2019), cross-read
# against the MAPA/Embrapa ZARC (Zoneamento Agrícola de Risco Climático) windows
# that condition rural credit and insurance.
#
# NOTE these are the *median* dates Tokki uses to centre its rainfall-onset scan,
# not fixed sowing dates: with useFixedPlantingDate = 0 the model still picks a
# year-specific date within the window from the weather. For soybean in the
# Cerrado the window opens at the end of the 30-day "vazio sanitário" (host-free
# period against Asian soybean rust), which is a regulated date, not an
# agronomic optimum.
PLANTING_DOY = {
    #        SB   MZ   MZ2
    "MT": {"SB": 288, "MZ": 305, "MZ2": 40},   # SB mid-Oct; safrinha ~9 Feb
    "GO": {"SB": 295, "MZ": 300, "MZ2": 45},
    "MS": {"SB": 290, "MZ": 285, "MZ2": 50},
    "PR": {"SB": 288, "MZ": 265, "MZ2": 50},   # PR first-crop maize starts Aug
    "RS": {"SB": 310, "MZ": 255, "MZ2": None}, # RS maize is a summer crop; no safrinha
}

# --- First/second crop maize area split ------------------------------------
# Fraction of the state's maize area that is safrinha. Basis: CONAB Séries
# Históricas de Área Plantada, milho 1a and 2a safra, averaged over recent
# seasons. Rounded to 2 dp; year-to-year variation is a few points, and the
# long-run trend is still upward, so refresh from CONAB rather than assuming
# these hold for a 1995-2025 hindcast — safrinha barely existed in the 1990s.
MZ2_SHARE = {
    "MT": 0.97,
    "GO": 0.94,
    "MS": 0.96,
    "PR": 0.86,
    "RS": 0.02,   # effectively absent; the split still runs so the rule is uniform
}

# --- Nitrogen --------------------------------------------------------------
# kg N/ha. "act" = a representative applied rate, "rec" = the agronomic
# recommendation. Basis: Embrapa Tecnologias de Produção de Soja and de Milho,
# and state fertiliser-recommendation manuals; NOT a chemical-use survey, so the
# act/rec gap here is far less well constrained than the NASS-based US values.
#
# Soybean is zero on both counts, for the same reason as in the US table:
# biological N fixation with Bradyrhizobium meets the crop's demand, and Embrapa
# explicitly advises against N on inoculated soybean. Brazilian practice follows
# this closely — soybean N use is near nil.
#
# Safrinha maize is fertilised well below first-crop maize because the yield
# expectation is lower and the season is short; published practice spans roughly
# 30-90 kg N/ha, commonly split between sowing and a V4-V6 topdress.
NITROGEN = {
    "SB":  {"act": 0.0,   "rec": 0.0},
    "MZ":  {"act": 100.0, "rec": 120.0},   # published range ~80-150
    "MZ2": {"act": 60.0,  "rec": 80.0},    # published range ~30-90
}

# --- Plant population ------------------------------------------------------
# plants/m2 at emergence (DSSAT PPOP). Basis: Embrapa Tecnologias de Produção.
# Soybean: recommended populations run 220,000-350,000 plants/ha (22-35 /m2),
#   with indeterminate Cerrado cultivars at the lower end and southern
#   determinate/semi-determinate material higher.
# Maize: 55,000-75,000 plants/ha first crop (5.5-7.5 /m2); safrinha is sown
#   thinner because the crop finishes on stored water and a retreating rainfall
#   season, typically 45,000-55,000 plants/ha.
DENSITY = {
    "MT": {"SB": 28.0, "MZ": 5.5, "MZ2": 5.0},
    "GO": {"SB": 28.0, "MZ": 5.5, "MZ2": 5.0},
    "MS": {"SB": 29.0, "MZ": 5.8, "MZ2": 5.0},
    "PR": {"SB": 30.0, "MZ": 6.5, "MZ2": 5.2},
    "RS": {"SB": 32.0, "MZ": 6.5, "MZ2": 5.0},
}

# --- Cultivars -------------------------------------------------------------
# Generic maturity cultivars from the shipped CUL files, assigned per state.
#
# Soybean maturity group by state. Basis: the Embrapa soybean edaphoclimatic
# adaptation regions and the published MG gradient across Brazil (broadly MG 5-6
# in Rio Grande do Sul rising to MG 8-9 in Mato Grosso).
#
# *** LIMITATION, READ BEFORE USING SOYBEAN RESULTS ***
# The generic "M GROUP n" cultivars in SBGRO048.CUL are parameterised on
# temperate germplasm. Brazilian low-latitude soybean relies on the long-juvenile
# trait, which delays floral induction under short tropical daylengths and is
# what makes soybean viable near the equator at all. A generic MG 8 carries no
# long-juvenile parameterisation, so at Mato Grosso latitudes it can be expected
# to flower too early and under-predict biomass and yield. This is a structural
# mismatch, not a calibration offset: fixing it means deriving cultivar
# coefficients (CSDL, PPSEN, and the vegetative-phase EM-FL) against Brazilian
# trial data, not rescaling the output.
#
# Maize is less exposed — it is day-neutral — but the tracked MZCER048.CUL is
# calibrated to US yields, and the Bolivia clone showed that calibration does not
# transfer to the tropics (it over-predicted maize badly there). Expect to
# recalibrate before reporting Brazilian yield levels.
SOY_MATURITY_GROUP = {"MT": 8, "GO": 7, "MS": 7, "PR": 6, "RS": 5}

# Maize cycle. Safrinha is sown to "precoce"/"superprecoce" (early/very early)
# hybrids so the crop escapes the end of the rains; first-crop maize in the
# south uses longer-cycle material.
MAIZE_CYCLE = {
    "MT": {"MZ": "MEDIUM", "MZ2": "SHORT"},
    "GO": {"MZ": "MEDIUM", "MZ2": "SHORT"},
    "MS": {"MZ": "MEDIUM", "MZ2": "SHORT"},
    "PR": {"MZ": "LONG",   "MZ2": "SHORT"},
    "RS": {"MZ": "LONG",   "MZ2": "SHORT"},
}

# Generic cultivar codes as they appear in the stock / calibrated *.CUL files.
MAIZE_CUL = {
    "LONG":   ("990001", "LONG SEASON"),
    "MEDIUM": ("990002", "MEDIUM SEASON"),
    "SHORT":  ("990003", "SHORT SEASON"),
}
SOY_CUL = {
    0: ("990013", "M GROUP   0"), 1: ("990001", "M GROUP   1"),
    2: ("990002", "M GROUP   2"), 3: ("990003", "M GROUP   3"),
    4: ("990004", "M GROUP   4"), 5: ("990005", "M GROUP   5"),
    6: ("990006", "M GROUP   6"), 7: ("990007", "M GROUP   7"),
    8: ("990008", "M GROUP   8"), 9: ("990009", "M GROUP   9"),
    10: ("990010", "M GROUP  10"),
}

# --- Soil ------------------------------------------------------------------
# Depth (cm) available to roots. The US table takes this from SSURGO's depth to
# the shallowest restrictive layer; Brazil has no open equivalent at grid scale.
#
# PLACEHOLDER. The dominant Cerrado soils (Latossolos / oxisols) are physically
# very deep, which argues for a large value, but subsoil aluminium toxicity and
# low base saturation restrict *effective* rooting to roughly 40-60 cm unless
# the profile has been limed and gypsum-treated — which on established cropland
# it usually has. 200 cm is the physically-deep end of that; it will tend to
# overstate the water a crop can reach in a dry spell, and so understate drought
# impact. Refine from RADAMBRASIL / Embrapa Solos profile data before using this
# model for drought or climate-risk conclusions.
DEFAULT_ROOTING_DEPTH_CM = 200

# ADM1 names as MapSPAM writes them (unaccented) -> UF code.
SPAM_ADM1_TO_UF = {
    "Mato Grosso": "MT",
    "Mato Grosso Do Sul": "MS",
    "Goias": "GO",
    "Parana": "PR",
    "Rio Grande Do Sul": "RS",
    "Minas Gerais": "MG",
    "Sao Paulo": "SP",
    "Santa Catarina": "SC",
    "Bahia": "BA",
    "Maranhao": "MA",
    "Tocantins": "TO",
    "Piaui": "PI",
    "Distrito Federal": "DF",
}


def cultivar_for(uf, slot):
    """Return the ("code", "name") generic cultivar for a state and crop slot."""
    if slot == "SB":
        return SOY_CUL[SOY_MATURITY_GROUP[uf]]
    return MAIZE_CUL[MAIZE_CYCLE[uf][slot]]


def slots_for(uf):
    """Crop slots modelled in a state, in input order."""
    slots = ["MZ", "SB"]
    if PLANTING_DOY[uf].get("MZ2") is not None:
        slots.append("MZ2")
    return slots


# ===========================================================================
# NATIONAL EXTENSION (2026-11-30): the other 22 UFs
# ===========================================================================
# The RDA study area became all of Brazil, so every UF with MapSPAM maize or
# soybean needs values. The five core states above are unchanged. The values
# below are coarser than the core ones: one judgement per UF from the CONAB
# crop calendar (Calendario de Plantio e Colheita de Graos), CONAB 1a/2a safra
# area series and Embrapa regional guidance, rounded. Most of these states hold
# little of the national area, but MATOPIBA (MA, TO, PI, BA) and MG/SP do not,
# and those are the entries worth refining first.
#
#   SB/MZ/MZ2  median sowing DOY (MZ2 None = no safrinha modelled)
#   share      safrinha fraction of the state's maize area (CONAB, recent seasons)
#   dens       plants/m2 for SB, MZ, MZ2
#   mg         soybean maturity group
#   cyc        maize cycle for MZ, MZ2
#
# Calendar notes. Roraima lies north of the equator and sows with its Apr-Sep
# rains; Amapa and northeastern Para sow soy in Jan-Feb; the semi-arid
# Northeast (CE, RN, PB, PE) sows maize at the Feb-Mar onset and Alagoas/Sergipe
# with the Apr-Aug coastal rains. Those seasons do not cross 1 January.
_NATIONAL = {
    # North
    "RO": dict(SB=290, MZ=300, MZ2=40,   share=0.85, dens=(28, 5.5, 5.0), mg=8, cyc=("MEDIUM", "SHORT")),
    "AC": dict(SB=300, MZ=290, MZ2=None, share=0.0,  dens=(28, 5.0, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "AM": dict(SB=300, MZ=300, MZ2=None, share=0.0,  dens=(28, 5.0, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "RR": dict(SB=130, MZ=135, MZ2=None, share=0.0,  dens=(28, 5.5, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "PA": dict(SB=330, MZ=335, MZ2=40,   share=0.50, dens=(28, 5.5, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "AP": dict(SB=15,  MZ=15,  MZ2=None, share=0.0,  dens=(28, 5.0, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "TO": dict(SB=305, MZ=315, MZ2=45,   share=0.60, dens=(28, 5.5, 5.0), mg=8, cyc=("MEDIUM", "SHORT")),
    # Northeast: MATOPIBA, then the semi-arid and coastal states
    "MA": dict(SB=320, MZ=330, MZ2=40,   share=0.35, dens=(28, 5.5, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "PI": dict(SB=325, MZ=335, MZ2=45,   share=0.30, dens=(28, 5.5, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "BA": dict(SB=315, MZ=320, MZ2=45,   share=0.20, dens=(28, 6.0, 5.0), mg=8, cyc=("MEDIUM", "SHORT")),
    "CE": dict(SB=45,  MZ=45,  MZ2=None, share=0.0,  dens=(28, 4.0, 4.0), mg=9, cyc=("SHORT", "SHORT")),
    "RN": dict(SB=45,  MZ=45,  MZ2=None, share=0.0,  dens=(28, 4.0, 4.0), mg=9, cyc=("SHORT", "SHORT")),
    "PB": dict(SB=45,  MZ=45,  MZ2=None, share=0.0,  dens=(28, 4.0, 4.0), mg=9, cyc=("SHORT", "SHORT")),
    "PE": dict(SB=45,  MZ=45,  MZ2=None, share=0.0,  dens=(28, 4.0, 4.0), mg=9, cyc=("SHORT", "SHORT")),
    "AL": dict(SB=140, MZ=140, MZ2=None, share=0.0,  dens=(28, 5.0, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    "SE": dict(SB=140, MZ=140, MZ2=None, share=0.0,  dens=(28, 5.0, 5.0), mg=9, cyc=("MEDIUM", "SHORT")),
    # Southeast
    "MG": dict(SB=300, MZ=295, MZ2=50,   share=0.35, dens=(28, 6.0, 5.0), mg=7, cyc=("MEDIUM", "SHORT")),
    "SP": dict(SB=300, MZ=290, MZ2=50,   share=0.60, dens=(28, 6.0, 5.0), mg=7, cyc=("MEDIUM", "SHORT")),
    "RJ": dict(SB=305, MZ=290, MZ2=None, share=0.0,  dens=(28, 5.5, 5.0), mg=7, cyc=("MEDIUM", "SHORT")),
    "ES": dict(SB=305, MZ=290, MZ2=None, share=0.0,  dens=(28, 5.5, 5.0), mg=8, cyc=("MEDIUM", "SHORT")),
    # South and Center-West
    "SC": dict(SB=315, MZ=260, MZ2=None, share=0.0,  dens=(32, 6.5, 5.0), mg=5, cyc=("LONG", "SHORT")),
    "DF": dict(SB=295, MZ=300, MZ2=45,   share=0.70, dens=(28, 5.5, 5.0), mg=7, cyc=("MEDIUM", "SHORT")),
}
for _uf, _v in _NATIONAL.items():
    assert _uf not in PLANTING_DOY, f"{_uf} is a core state; edit it above instead"
    PLANTING_DOY[_uf] = {"SB": _v["SB"], "MZ": _v["MZ"], "MZ2": _v["MZ2"]}
    MZ2_SHARE[_uf] = _v["share"]
    DENSITY[_uf] = dict(zip(("SB", "MZ", "MZ2"), (float(d) for d in _v["dens"])))
    SOY_MATURITY_GROUP[_uf] = _v["mg"]
    MAIZE_CYCLE[_uf] = {"MZ": _v["cyc"][0], "MZ2": _v["cyc"][1]}

SPAM_ADM1_TO_UF.update({
    "Acre": "AC", "Alagoas": "AL", "Amapa": "AP", "Amazonas": "AM", "Ceara": "CE",
    "Espirito Santo": "ES", "Para": "PA", "Paraiba": "PB", "Pernambuco": "PE",
    "Rio De Janeiro": "RJ", "Rio Grande Do Norte": "RN", "Rondonia": "RO",
    "Roraima": "RR", "Sergipe": "SE",
})
