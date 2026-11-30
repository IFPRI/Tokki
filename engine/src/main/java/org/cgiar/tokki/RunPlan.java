package org.cgiar.tokki;

import java.nio.file.Path;
import java.util.List;
import java.util.Map;

/**
 * Where one run reads its inputs and writes its outputs, for configs that use the
 * {@code paths:} block (the multi-country layout). Legacy configs without that block
 * have no RunPlan and keep the historical ./res layout.
 *
 * @param configFile    the config file passed on the command line
 * @param repoRoot      $TOKKI_HOME, or the current directory
 * @param runDir        runs/<country>/<runId>/ — the run's private working directory
 * @param dssat         stock DSSAT directory (DSCSM048.EXE + stock data files)
 * @param calibration   overlay directories copied over the stock files, in order (later wins)
 * @param inputs        directory holding the unit-information table and the soil file
 * @param staticDir     directory holding unit-information.schema.json and CO2048.csv
 * @param weather       the weather set directory (one .WTH per cell)
 * @param keepThreads   keep runDir/threads after a successful run (always kept on failure)
 * @param merged        the fully merged config, written to the run folder for provenance
 */
public record RunPlan(
        Path configFile,
        Path repoRoot,
        String runId,
        Path runDir,
        Path dssat,
        List<Path> calibration,
        Path inputs,
        Path staticDir,
        Path weather,
        boolean keepThreads,
        Map<String, Object> merged
)
{
}
