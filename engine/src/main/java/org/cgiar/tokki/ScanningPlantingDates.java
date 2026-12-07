package org.cgiar.tokki;

// Java utilities
import java.io.File;
import java.io.FileNotFoundException;
import java.util.ArrayList;
import java.util.List;
import java.util.Scanner;
import java.util.TreeMap;
import java.util.concurrent.Callable;

// ScanningPlantingDates class
// For each simulation year, detects the agronomic onset of the rainy season within a
// ±windowHalfDays window around the median planting date, using:
//   1. A minimum TMIN gate (crop-specific)
//   2. An onset trigger  : cumulative rainfall over the next onsetDays days >= onsetRainfallMm
//   3. A false-start check: no dry spell longer than drySpellMaxDays in the following
//      falseStartDays days (a day is dry below dryDayMm)
//   4. Optional pre-wetting test: rain since preWetStartDoy, up to the day before the
//      candidate, must reach preWetRainfallMm. Farmers wait for the soil to be wetted, so in
//      dry springs sowing moves later. Off unless the config sets plantingScan.<crop>.
// Criteria: PlantingScanCriteria (built-in per crop; the config's plantingScan.<slot> and the
// unit-information entry's own plantingScan override them, the entry winning).
// Falls back to the maximum 5-day rainfall within the window when no onset passes all tests.
public class ScanningPlantingDates implements Callable<Object[]>
{
    int medianPlantingDate;
    String weatherFileName;
    String cropCode;
    int firstYear;
    int numberOfYears;
    final ConsoleProgress plantingScanProgress;
    final java.util.Map<String, Object> entryScan;   // the crop entry's plantingScan, or null

    ScanningPlantingDates(int medianPlantingDate, String weatherFileName, String cropCode,
                          int firstYear, int numberOfYears, ConsoleProgress plantingScanProgress)
    {
        this(medianPlantingDate, weatherFileName, cropCode, firstYear, numberOfYears, plantingScanProgress, null);
    }

    ScanningPlantingDates(int medianPlantingDate, String weatherFileName, String cropCode,
                          int firstYear, int numberOfYears, ConsoleProgress plantingScanProgress,
                          java.util.Map<String, Object> entryScan)
    {
        this.entryScan          = entryScan;
        this.medianPlantingDate = medianPlantingDate;
        this.weatherFileName    = weatherFileName;
        this.cropCode           = cropCode;
        this.firstYear          = firstYear;
        this.numberOfYears      = numberOfYears;
        this.plantingScanProgress = plantingScanProgress;
    }

    @Override
    public Object[] call()
    {
        // Crop-specific onset criteria
        PlantingScanCriteria c = PlantingScanCriteria.forEntry(cropCode, App.plantingScan, entryScan);

        // Parse entire weather file into TreeMap<YYYYDDD, [rain, tmin]>
        // Key is the raw integer from column 1 (e.g. 2021135 for 2021 day 135).
        // TreeMap ordering is correct because YYYYDDD integers are monotonically
        // increasing across year boundaries (2021365 < 2022001).
        TreeMap<Integer, double[]> weatherByDay = new TreeMap<>();
        try
        {
            File wtgFile = new File(App.directoryWeather + weatherFileName);
            try (Scanner wtg = new Scanner(wtgFile))
            {
                while (wtg.hasNextLine())
                {
                    String line   = wtg.nextLine().trim();
                    String[] vals = line.split("\\s+");
                    // Data rows: 5 columns, first column is exactly 7 numeric characters (YYYYDDD)
                    if (vals.length == 5 && vals[0].length() == 7 && Utility.isNumeric(vals[0]))
                    {
                        try
                        {
                            int    yyyyddd = Integer.parseInt(vals[0]);
                            double rain    = Double.parseDouble(vals[4]);  // RAIN column
                            double tmin    = Double.parseDouble(vals[3]);  // TMIN column
                            weatherByDay.put(yyyyddd, new double[]{ rain, tmin });
                        }
                        catch (NumberFormatException ignored) { }
                    }
                }
            }
        }
        catch (FileNotFoundException | StringIndexOutOfBoundsException ex)
        {
            System.err.println("> Weather file scanning error for " + weatherFileName
                    + " (" + ex + "). Using median planting date for all years.");
        }

        // Flat sorted list of day keys — used for index-based look-ahead
        List<Integer> allDays = new ArrayList<>(weatherByDay.keySet());

        // For each simulation year, determine the optimal planting date
        String keyPrefix = weatherFileName.split("\\.")[0] + "_" + cropCode;
        TreeMap<Integer, Integer> yearToPlantingDate = new TreeMap<>();

        for (int yr = firstYear; yr < firstYear + numberOfYears; yr++)
        {
            int ddd = findOnsetDate(yr, medianPlantingDate, c, weatherByDay, allDays);
            yearToPlantingDate.put(yr, ddd);
            if (App.verbose)
                System.out.println("> " + keyPrefix + "_" + yr + " → planting DDD " + ddd);
        }

        if (plantingScanProgress != null)
            plantingScanProgress.step();

        return new Object[] { keyPrefix, yearToPlantingDate };
    }

    // -------------------------------------------------------------------------
    // Core algorithm
    // -------------------------------------------------------------------------

    private int findOnsetDate(int year, int medianDDD, PlantingScanCriteria c,
                              TreeMap<Integer, double[]> weatherByDay, List<Integer> allDays)
    {
        int windowHalfDays = c.windowHalfDays();
        if (allDays.isEmpty()) return medianDDD;

        // Compute window bounds as indices into allDays
        int centerIdx = indexOfClosestKey(allDays, year * 1000 + medianDDD);
        if (centerIdx < 0) return medianDDD;

        int startIdx = Math.max(0,                centerIdx - windowHalfDays);
        int endIdx   = Math.min(allDays.size()-1, centerIdx + windowHalfDays);

        // Scan candidates earliest → latest within the window
        for (int idx = startIdx; idx <= endIdx; idx++)
        {
            int candidateKey = allDays.get(idx);

            // Candidates must lie inside `year`. This method returns a bare DOY and the
            // caller pairs it with `year`, so a candidate drawn from an adjacent calendar
            // year would be planted 365 days off. With windowHalfDays = 30 for every crop,
            // any median within 30 days of a year boundary spans two calendar years —
            // reachable for southern-hemisphere sowing windows that straddle 1 January
            // (e.g. sorghum 16 Oct – 15 Jan). Such windows are truncated at the year
            // boundary rather than silently wrapped.
            // The look-ahead tests below deliberately still read past the boundary: rain
            // expected in early January is a legitimate reason to sow in late December.
            if (candidateKey / 1000 != year) continue;

            double[] day     = weatherByDay.get(candidateKey);

            // 1. Temperature gate
            if (day[1] < c.tminThreshold()) continue;

            // 2. Pre-wetting: rain since preWetStartDoy (this year, or last year when the
            //    candidate falls before that day) up to the day before the candidate
            if (c.preWetRainfallMm() > 0)
            {
                int doy = candidateKey % 1000;
                int startKey = (doy >= c.preWetStartDoy() ? year : year - 1) * 1000 + c.preWetStartDoy();
                double wet = 0;
                for (double[] d : weatherByDay.subMap(startKey, true, candidateKey, false).values())
                    wet += d[0];
                if (wet < c.preWetRainfallMm() - 1e-6) continue;   // tolerance: sums of 0.1 mm values
            }

            // 3. Onset trigger: cumulative rainfall over next onsetDays days
            double onsetSum = sumRainfall(idx, c.onsetDays(), allDays, weatherByDay);
            if (onsetSum < c.onsetRainfallMm() - 1e-6) continue;

            // 4. False-start check: no dry spell > drySpellMaxDays in the following falseStartDays days
            if (hasFalseStart(idx + 1, c.falseStartDays(), c.drySpellMaxDays(), c.dryDayMm(), allDays, weatherByDay)) continue;

            // Valid onset found — return the DDD part of YYYYDDD
            return candidateKey % 1000;
        }

        // Fallback: pick the day with the highest 5-day cumulative rainfall
        return fallbackMaxRainfall(year, medianDDD, startIdx, endIdx, allDays, weatherByDay);
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    /** Index of the entry whose key is closest to and >= targetKey, or -1 if none. */
    private int indexOfClosestKey(List<Integer> allDays, int targetKey)
    {
        for (int i = 0; i < allDays.size(); i++)
            if (allDays.get(i) >= targetKey) return i;
        return -1;
    }

    /** Cumulative rainfall over `days` consecutive entries starting at index `startIdx`. */
    private double sumRainfall(int startIdx, int days,
                               List<Integer> allDays,
                               TreeMap<Integer, double[]> weatherByDay)
    {
        double sum = 0;
        int end = Math.min(startIdx + days, allDays.size());
        for (int i = startIdx; i < end; i++)
        {
            double[] d = weatherByDay.get(allDays.get(i));
            if (d != null) sum += d[0];
        }
        return sum;
    }

    /**
     * Returns true if there is a dry spell longer than maxDrySpell consecutive days
     * within the next lookAheadDays entries starting at index startIdx.
     * A day is considered dry when daily rainfall < dryDayMm (1 mm by default).
     */
    private boolean hasFalseStart(int startIdx, int lookAheadDays, int maxDrySpell, double dryDayMm,
                                  List<Integer> allDays,
                                  TreeMap<Integer, double[]> weatherByDay)
    {
        int consecutiveDry = 0;
        int end = Math.min(startIdx + lookAheadDays, allDays.size());
        for (int i = startIdx; i < end; i++)
        {
            double[] d = weatherByDay.get(allDays.get(i));
            if (d != null && d[0] < dryDayMm)
            {
                consecutiveDry++;
                if (consecutiveDry > maxDrySpell) return true;
            }
            else
            {
                consecutiveDry = 0;
            }
        }
        return false;
    }

    /** Fallback: return the DDD with the highest 5-day cumulative rainfall in the window.
     *  Constrained to `year` for the same reason as the onset scan; if the window holds no
     *  day inside `year` the median planting date is returned unchanged. */
    private int fallbackMaxRainfall(int year, int medianDDD, int startIdx, int endIdx,
                                    List<Integer> allDays,
                                    TreeMap<Integer, double[]> weatherByDay)
    {
        int    bestKey  = -1;
        double bestRain = -1;
        for (int i = startIdx; i <= endIdx; i++)
        {
            int key = allDays.get(i);
            if (key / 1000 != year) continue;
            double rain5 = sumRainfall(i, 5, allDays, weatherByDay);
            if (rain5 > bestRain)
            {
                bestRain = rain5;
                bestKey  = key;
            }
        }
        return bestKey < 0 ? medianDDD : bestKey % 1000;
    }
}
