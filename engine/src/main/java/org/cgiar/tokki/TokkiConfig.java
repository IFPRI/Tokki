package org.cgiar.tokki;

public record TokkiConfig(
        String tableNameUnitInformation,
        String countryCode,
        String soilFileName,
        int numberOfThreads,
        int limitForDebugging,
        boolean scenarioCombinations,
        boolean useRecommendedNitrogenFertilizerRateOverride,
        boolean useRecordedWaterSupplyOverride,
        Object[] nitrogenFertilizerRates,
        Object[] atmosphericCO2Values,
        DirectoryLayout directories,
        boolean[] switchScenarios,
        boolean useFixedPlantingDate,
        int fixedPlantingDate,
        int firstPlantingYear,
        int numberOfYears,
        int latBandSize,
        int rainfedWaterTableDepth,   // cm; -99 = none (default)
        int irrigatedWaterTableDepth, // cm; -99 = none (default), 0 = half the rooting depth (legacy)
        boolean riceUpland,           // riceSystem: upland -> dry-seeded, unbunded rice; default paddy
        RunPlan run,  // null for legacy configs without a paths: block
        java.util.Map<String, java.util.Map<String, Object>> plantingScan   // per crop slot; empty = built-in criteria
)
{
}