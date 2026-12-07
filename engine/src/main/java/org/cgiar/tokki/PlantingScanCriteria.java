package org.cgiar.tokki;

import java.util.Map;

/**
 * Sowing-date scan criteria for one crop slot (see {@link ScanningPlantingDates}).
 *
 * Built-in values per crop come from {@link #defaults(String)}; a config can override any of
 * them per crop slot:
 * <pre>
 * plantingScan:
 *   SB:
 *     preWetStartDoy: 244     # count rain from 1 Sep ...
 *     preWetRainfallMm: 60    # ... and require 60 mm before an onset can count
 * </pre>
 *
 * @param tminThreshold     candidate day's TMIN must reach this (deg C)
 * @param onsetRainfallMm   rain over the candidate day and the next onsetDays-1 days (mm)
 * @param onsetDays         length of the onset window (days)
 * @param drySpellMaxDays   false start: a dry spell longer than this ...
 * @param falseStartDays    ... within this many days after the candidate day
 * @param dryDayMm          a day with less rain than this is dry (mm)
 * @param windowHalfDays    scan +/- this many days around the median planting date
 * @param preWetStartDoy    day of year from which rain is accumulated for the pre-wetting test
 * @param preWetRainfallMm  rain from preWetStartDoy up to the day before the candidate must
 *                          reach this (mm); 0 = test off (default)
 */
public record PlantingScanCriteria(
        int tminThreshold,
        int onsetRainfallMm,
        int onsetDays,
        int drySpellMaxDays,
        int falseStartDays,
        double dryDayMm,
        int windowHalfDays,
        int preWetStartDoy,
        double preWetRainfallMm)
{
    /** Built-in criteria; the first five values are the historical Utility.getPlantingDateCriteria table. */
    static PlantingScanCriteria defaults(String cropCode)
    {
        int[] c = Utility.getPlantingDateCriteria(cropCode);
        return new PlantingScanCriteria(c[0], c[1], c[2], c[3], 30, 1.0, c[4], 1, 0);
    }

    /** Built-in criteria for the crop slot, with the config's plantingScan.&lt;slot&gt; keys applied. */
    static PlantingScanCriteria forCrop(String cropCode, Map<String, Map<String, Object>> overrides)
    {
        return forEntry(cropCode, overrides, null);
    }

    /**
     * Criteria for one unit-information crop entry. Precedence: the entry's own plantingScan
     * object (written by tokki.units.planting_rules, e.g. by agro-ecological zone) wins over
     * the config's plantingScan.&lt;slot&gt;, which wins over the built-in values.
     */
    static PlantingScanCriteria forEntry(String cropCode, Map<String, Map<String, Object>> overrides,
                                         Map<String, Object> entry)
    {
        PlantingScanCriteria c = defaults(cropCode);
        if (overrides != null && overrides.get(cropCode) != null)
            c = c.with(overrides.get(cropCode), "plantingScan." + cropCode);
        if (entry != null && !entry.isEmpty())
            c = c.with(entry, "unit-information plantingScan (" + cropCode + ")");
        return c;
    }

    /** These criteria with the keys in {@code o} replaced. */
    PlantingScanCriteria with(Map<String, Object> o, String where)
    {
        PlantingScanCriteria d = this;
        for (String k : o.keySet())
            if (!KEYS.contains(k))
                throw new IllegalArgumentException(where + ": unknown key '" + k + "' (known: " + KEYS + ")");
        return new PlantingScanCriteria(
                i(o, "tminThreshold", d.tminThreshold),
                i(o, "onsetRainfallMm", d.onsetRainfallMm),
                i(o, "onsetDays", d.onsetDays),
                i(o, "drySpellMaxDays", d.drySpellMaxDays),
                i(o, "falseStartDays", d.falseStartDays),
                x(o, "dryDayMm", d.dryDayMm),
                i(o, "windowHalfDays", d.windowHalfDays),
                i(o, "preWetStartDoy", d.preWetStartDoy),
                x(o, "preWetRainfallMm", d.preWetRainfallMm));
    }

    private static final java.util.List<String> KEYS = java.util.List.of(
            "tminThreshold", "onsetRainfallMm", "onsetDays", "drySpellMaxDays", "falseStartDays",
            "dryDayMm", "windowHalfDays", "preWetStartDoy", "preWetRainfallMm");

    private static int i(Map<String, Object> o, String k, int d)
    {
        return o.containsKey(k) ? ((Number) o.get(k)).intValue() : d;
    }

    private static double x(Map<String, Object> o, String k, double d)
    {
        return o.containsKey(k) ? ((Number) o.get(k)).doubleValue() : d;
    }

    @Override
    public String toString()
    {
        return "TMIN>=" + tminThreshold + " onset " + onsetRainfallMm + "mm/" + onsetDays + "d, no dry spell >"
                + drySpellMaxDays + "d (<" + dryDayMm + "mm) in " + falseStartDays + "d, window +/-" + windowHalfDays
                + (preWetRainfallMm > 0 ? ", >=" + preWetRainfallMm + "mm since DOY " + preWetStartDoy : "");
    }
}
