#!/usr/bin/env python3
"""Saxton & Rawls (2006) texture-to-hydraulic pedotransfer, as used for US.SOL.

Saxton, K.E. & Rawls, W.J. (2006). "Soil Water Characteristic Estimates by
Texture and Organic Matter for Hydrologic Solutions." Soil Sci. Soc. Am. J.
70:1569-1578.

WHY THIS FILE EXISTS
--------------------
The script that generated `data/usa/inputs/US.SOL` ("ISRIC SoilGrids v2 + HC27" per its
headers) is not in this repository. Rather than invent a second, different
pedotransfer for Brazil -- which would put a methodological discontinuity right
through the middle of a US-vs-Brazil comparison -- the US relationships were
recovered by regression against the 47,707 existing US profiles and identified:
they reproduce Saxton & Rawls (2006) to within the 3-decimal rounding of the
stored values. `validate_against_us_sol()` re-checks that claim on demand.

So Brazilian soils are built on the same basis as the US ones, using the
published equations directly. That matters at the Brazilian end of the texture
range: the US profiles top out near 36% clay, while Cerrado Latossolos commonly
run 50-70%, and a curve fitted only to US data drifts once extrapolated that far
(at 70% clay the fitted form gives SDUL 0.570 against Saxton's 0.518). The
published equations stay physically grounded there; the fitted ones do not.

Inputs are percentages by weight (sand, clay) and organic carbon as a percentage;
outputs are DSSAT volumetric water contents (cm3/cm3) and SSKS in cm/h.
"""
import math

OM_PER_OC = 1.724   # van Bemmelen: organic matter = organic carbon x 1.724


def _theta_33(sand, clay, om):
    """Water content at -33 kPa (field capacity), Saxton & Rawls eq. 2 + 3."""
    S, C, OM = sand / 100.0, clay / 100.0, om / 100.0
    t = (-0.251 * S + 0.195 * C + 0.011 * OM
         + 0.006 * (S * OM) - 0.027 * (C * OM) + 0.452 * (S * C) + 0.299)
    return t + (1.283 * t * t - 0.374 * t - 0.015)


def _theta_1500(sand, clay, om):
    """Water content at -1500 kPa (wilting point), eq. 1."""
    S, C, OM = sand / 100.0, clay / 100.0, om / 100.0
    t = (-0.024 * S + 0.487 * C + 0.006 * OM
         + 0.005 * (S * OM) - 0.013 * (C * OM) + 0.068 * (S * C) + 0.031)
    return t + (0.14 * t - 0.02)


def _theta_sat(sand, clay, om, t33):
    """Saturated water content (total porosity), eq. 4 + 5."""
    S, C, OM = sand / 100.0, clay / 100.0, om / 100.0
    ts33 = (0.278 * S + 0.034 * C + 0.022 * OM
            - 0.018 * (S * OM) - 0.027 * (C * OM) - 0.584 * (S * C) + 0.078)
    ts33 = ts33 + (0.636 * ts33 - 0.107)
    return t33 + ts33 - 0.097 * S + 0.043


def hydraulic(sand, clay, oc):
    """Return (SLLL, SDUL, SSAT, SSKS) for one layer.

    SSKS is Saxton & Rawls eq. 16, Ks = 1930 (theta_s - theta_33)^(3 - lambda),
    converted from mm/h to the cm/h DSSAT expects.
    """
    om = oc * OM_PER_OC
    t1500 = _theta_1500(sand, clay, om)
    t33 = _theta_33(sand, clay, om)
    tsat = _theta_sat(sand, clay, om, t33)

    # Physical ordering can be violated by the regression equations at extreme
    # textures; enforce it rather than emit a profile DSSAT will reject.
    t1500 = max(0.01, min(t1500, 0.55))
    t33 = max(t1500 + 0.01, min(t33, 0.65))
    tsat = max(t33 + 0.01, min(tsat, 0.75))

    # Campbell slope from the two retention points.
    B = (math.log(1500.0) - math.log(33.0)) / (math.log(t33) - math.log(t1500))
    lam = 1.0 / B
    ks_mm_h = 1930.0 * (tsat - t33) ** (3.0 - lam)
    return t1500, t33, tsat, ks_mm_h / 10.0


def validate_against_us_sol(path=None, max_profiles=4000):
    """Re-derive SLLL/SDUL/SSAT/SSKS from each US layer's texture and compare."""
    if path is None:
        from tokki import paths
        path = paths.inputs("usa") / "US.SOL"
    import numpy as np
    got, exp = [], []
    nprof, inlay = 0, False
    with open(path, errors="replace") as f:
        for line in f:
            if line.startswith("*US"):
                nprof += 1
                inlay = False
            if line.startswith("@  SLB"):
                inlay = True
                continue
            if inlay:
                t = line.split()
                if len(t) >= 17 and t[0].isdigit():
                    try:
                        ll, dul, sat, ks = (float(t[2]), float(t[3]), float(t[4]), float(t[6]))
                        oc, cl, si = float(t[8]), float(t[9]), float(t[10])
                    except ValueError:
                        continue
                    exp.append((ll, dul, sat, ks))
                    got.append(hydraulic(100.0 - cl - si, cl, oc))
                else:
                    inlay = False
            if nprof > max_profiles:
                break
    g, e = np.array(got), np.array(exp)
    print(f"compared {len(g)} layers from {path}")
    for i, name in enumerate(("SLLL", "SDUL", "SSAT", "SSKS")):
        d = np.abs(g[:, i] - e[:, i])
        print(f"  {name}: mean|diff|={d.mean():.5f}  p99={np.percentile(d, 99):.5f}  max={d.max():.5f}")
    return g, e


if __name__ == "__main__":
    validate_against_us_sol()
