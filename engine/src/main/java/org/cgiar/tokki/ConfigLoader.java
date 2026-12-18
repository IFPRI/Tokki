package org.cgiar.tokki;

// Java utilities
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Path;
import java.time.LocalDateTime;
import java.time.format.DateTimeFormatter;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

// SnakeYAML utilities
import org.yaml.snakeyaml.Yaml;

// ConfigLoader class
public final class ConfigLoader
{
    private ConfigLoader() {}

    public static TokkiConfig load(String configPath, String separator) throws IOException {
        return load(configPath, separator, null);
    }

    /**
     * Loads a config file. Two optional features support the multi-country layout:
     *
     * <ul>
     * <li>{@code extends: <file>} (or a list of files), resolved relative to the config
     *     file. Parents are loaded first and deep-merged; keys in the child win, maps merge
     *     recursively, lists are replaced whole.</li>
     * <li>{@code paths:} — when present, inputs are read from the data tree and every run
     *     gets its own working directory under runs/ (see {@link RunPlan}). When absent, the
     *     historical ./&lt;working&gt;/ layout from the {@code directory:} block is used.</li>
     * </ul>
     */
    @SuppressWarnings("unchecked")
    public static TokkiConfig load(String configPath, String separator, String runIdOverride) throws IOException {

        Path configFile = Path.of(configPath).toAbsolutePath().normalize();
        Map<String, Object> config = loadMerged(configFile, new HashSet<>());

        String tableNameUnitInformation = (String) config.get("tableNameUnitInformation");
        String countryCode = (String) config.get("countryCode");

        // Name of the DSSAT soil file in the input directory. Its base name must match the
        // two-character prefix of every soilProfileId, because the thread writers derive the
        // per-thread copy's filename from that prefix (soilProfileID.substring(0,2)+".SOL").
        // Set explicitly rather than derived from countryCode: the first two letters of an
        // ISO3 code are not a reliable ISO2 (CHL and CHN both give "CH").
        String soilFileName = config.containsKey("soilFileName")
                ? (String) config.get("soilFileName")
                : "US.SOL";   // historical default, keeps existing configs working

        int numberOfThreads = (int) config.get("numberOfThreads");
        int limitForDebugging = (int) config.get("limitForDebugging");
        boolean scenarioCombinations = (int) config.get("scenarioCombinations") > 0;

        boolean useRecommendedNitrogenFertilizerRateOverride =
                (int) config.get("useRecommendedNitrogenFertilizerRateOverride") > 0;
        boolean useRecordedWaterSupplyOverride =
                (int) config.get("useRecordedWaterSupplyOverride") > 0;

        List<Integer> nitrogenFertilizerRatesList = (List<Integer>) config.get("nitrogenFertilizerRates");
        Object[] nitrogenFertilizerRates = nitrogenFertilizerRatesList.toArray();

        List<Integer> atmosphericCO2List = (List<Integer>) config.get("atmosphericCO2");
        Object[] atmosphericCO2Values = atmosphericCO2List.toArray();

        Map<String, String> directories = config.containsKey("directory")
                ? (Map<String, String>) config.get("directory")
                : new LinkedHashMap<>();
        RunPlan run = null;
        DirectoryLayout layout;
        if (config.containsKey("paths"))
        {
            run = runPlan(configFile, config, countryCode, runIdOverride);
            String working = run.runDir() + separator;
            String temp = working + dir(directories, "temp", ".temp") + separator;
            layout = new DirectoryLayout(
                    working,
                    run.weather() + separator,
                    working + "dssat" + separator,
                    working + "input" + separator,
                    working + dir(directories, "threads", "threads") + separator,
                    working + dir(directories, "result", "result") + separator,
                    temp + dir(directories, "summary", "summary") + separator,
                    temp + dir(directories, "flowering", "flowering") + separator,
                    temp + dir(directories, "plantingDates", "planting") + separator,
                    temp + dir(directories, "errors", "error") + separator
            );
        }
        else
        {
            String working = "." + separator + directories.get("working") + separator;
            layout = new DirectoryLayout(
                    working,
                    working + "weather" + separator + directories.get("weather") + separator,
                    working + directories.get("source") + separator,
                    working + directories.get("input") + separator,
                    working + directories.get("threads") + separator,
                    working + directories.get("result") + separator,
                    working + directories.get("temp") + separator + directories.get("summary") + separator,
                    working + directories.get("temp") + separator + directories.get("flowering") + separator,
                    working + directories.get("temp") + separator + directories.get("plantingDates") + separator,
                    working + directories.get("temp") + separator + directories.get("errors") + separator
            );
        }

        Map<String, Integer> scenarioSwitches = (Map<String, Integer>) config.get("scenarioSwitch");
        boolean[] switchScenarios = new boolean[7];
        switchScenarios[0] = scenarioSwitches.get("waterManagement") > 0;
        switchScenarios[1] = scenarioSwitches.get("fertilizer") > 0;
        switchScenarios[2] = scenarioSwitches.get("manure") > 0;
        switchScenarios[3] = scenarioSwitches.get("residue") > 0;
        switchScenarios[4] = scenarioSwitches.get("plantingWindow") > 0;
        switchScenarios[5] = scenarioSwitches.get("plantingDensity") > 0;
        switchScenarios[6] = scenarioSwitches.get("CO2fertilization") > 0;

        Map<String, Integer> plantingDateOptions = (Map<String, Integer>) config.get("plantingDateOptions");
        boolean useFixedPlantingDate = plantingDateOptions.get("useFixedPlantingDate") > 0;
        int fixedPlantingDate = plantingDateOptions.get("fixedPlantingDate");
        int firstPlantingYear = (int)config.get("firstPlantingYear");
        int numberOfYears = (int)config.get("numberOfYears");
        int latBandSize = config.containsKey("latBandSize") ? (int) config.get("latBandSize") : 10;
        int rainfedWaterTableDepth = config.containsKey("rainfedWaterTableDepth")
                ? ((Number) config.get("rainfedWaterTableDepth")).intValue() : -99;
        int irrigatedWaterTableDepth = config.containsKey("irrigatedWaterTableDepth")
                ? ((Number) config.get("irrigatedWaterTableDepth")).intValue() : -99;
        // Rice system: "paddy" (default: transplanted, bunded, flooded) or "upland" (dry-seeded,
        // unbunded, rain-fed unless the entry is irrigated). CERES-Rice treats an unbunded field
        // as upland, where drought stress applies.
        String riceSystem = config.containsKey("riceSystem") ? String.valueOf(config.get("riceSystem")) : "paddy";
        if (!riceSystem.equals("paddy") && !riceSystem.equals("upland"))
            throw new IllegalArgumentException("riceSystem must be paddy or upland, got: " + riceSystem);
        boolean riceUpland = riceSystem.equals("upland");

        // Sowing-date scan overrides per crop slot (see PlantingScanCriteria)
        Map<String, Map<String, Object>> plantingScan = config.containsKey("plantingScan")
                ? (Map<String, Map<String, Object>>) config.get("plantingScan")
                : new LinkedHashMap<>();

        return new TokkiConfig(
                tableNameUnitInformation,
                countryCode,
                soilFileName,
                numberOfThreads,
                limitForDebugging,
                scenarioCombinations,
                useRecommendedNitrogenFertilizerRateOverride,
                useRecordedWaterSupplyOverride,
                nitrogenFertilizerRates,
                atmosphericCO2Values,
                layout,
                switchScenarios,
                useFixedPlantingDate,
                fixedPlantingDate,
                firstPlantingYear,
                numberOfYears,
                latBandSize,
                rainfedWaterTableDepth,
                irrigatedWaterTableDepth,
                riceUpland,
                run,
                plantingScan
        );
    }

    private static String dir(Map<String, String> directories, String key, String fallback)
    {
        String v = directories.get(key);
        return v != null ? v : fallback;
    }

    // ---- extends: ---------------------------------------------------------------------

    @SuppressWarnings("unchecked")
    static Map<String, Object> loadMerged(Path file, Set<Path> seen) throws IOException
    {
        if (!seen.add(file))
            throw new IOException("Circular 'extends' at " + file);
        Map<String, Object> cfg;
        try (InputStream in = new FileInputStream(file.toFile()))
        {
            cfg = new Yaml().load(in);
        }
        if (cfg == null)
            cfg = new LinkedHashMap<>();
        Object ext = cfg.remove("extends");
        if (ext == null)
            return cfg;
        List<String> parents = ext instanceof List ? (List<String>) ext : List.of((String) ext);
        Map<String, Object> base = new LinkedHashMap<>();
        for (String p : parents)
            base = deepMerge(base, loadMerged(file.getParent().resolve(p).normalize(), seen));
        return deepMerge(base, cfg);
    }

    @SuppressWarnings("unchecked")
    static Map<String, Object> deepMerge(Map<String, Object> base, Map<String, Object> over)
    {
        Map<String, Object> out = new LinkedHashMap<>(base);
        for (Map.Entry<String, Object> e : over.entrySet())
        {
            Object b = out.get(e.getKey());
            if (b instanceof Map && e.getValue() instanceof Map)
                out.put(e.getKey(), deepMerge((Map<String, Object>) b, (Map<String, Object>) e.getValue()));
            else
                out.put(e.getKey(), e.getValue());
        }
        return out;
    }

    // ---- paths: -----------------------------------------------------------------------

    /*
     * paths:
     *   data:        root of the data tree    (default $TOKKI_DATA, else <repo>/data)
     *   runsRoot:    root of run folders      (default $TOKKI_RUNS, else <repo>/runs)
     *   dssat:       stock DSSAT, under data  (default dssat)
     *   inputs:      table + soil, under data (required)
     *   weather:     weather set, under data  (required)
     *   calibration: CUL overlay dir(s), under the repo (optional; later entries win)
     *   static:      schema + CO2, under the repo (default engine/static)
     *   runs:        subfolder of runsRoot    (default lower-case countryCode)
     * Absolute paths are used as given; "repo:<path>" is resolved under <repo>.
     * <repo> is $TOKKI_HOME, else the current directory.
     */
    @SuppressWarnings("unchecked")
    private static RunPlan runPlan(Path configFile, Map<String, Object> config, String countryCode,
                                   String runIdOverride) throws IOException
    {
        Map<String, Object> p = (Map<String, Object>) config.get("paths");
        Path home = envPath("TOKKI_HOME", Path.of("").toAbsolutePath());
        Path data = p.containsKey("data") ? under(home, (String) p.get("data")) : envPath("TOKKI_DATA", home.resolve("data"));
        Path runsRoot = p.containsKey("runsRoot") ? under(home, (String) p.get("runsRoot")) : envPath("TOKKI_RUNS", home.resolve("runs"));

        for (String key : new String[] {"inputs", "weather"})
            if (!p.containsKey(key))
                throw new IOException("paths." + key + " is required in " + configFile);

        List<Path> calibration = new ArrayList<>();
        Object cal = p.get("calibration");
        if (cal instanceof String s)
            calibration.add(under(home, s));
        else if (cal instanceof List<?> l)
            for (Object o : l)
                calibration.add(under(home, (String) o));

        String runId = runIdOverride;
        if (runId == null || runId.isBlank())
        {
            String base = configFile.getFileName().toString().replaceFirst("\\.ya?ml$", "");
            runId = base + "_" + LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyyMMdd-HHmmss"));
        }
        String sub = p.containsKey("runs") ? (String) p.get("runs") : countryCode.toLowerCase();

        Object keep = config.get("keepThreads");
        boolean keepThreads = keep instanceof Boolean b ? b : keep instanceof Integer i && i > 0;

        return new RunPlan(
                configFile,
                home,
                runId,
                runsRoot.resolve(sub).resolve(runId),
                under(data, p.containsKey("dssat") ? (String) p.get("dssat") : "dssat"),
                calibration,
                under(data, (String) p.get("inputs")),
                under(home, p.containsKey("static") ? (String) p.get("static") : "engine/static"),
                under(data, (String) p.get("weather")),
                keepThreads,
                config
        );
    }

    private static Path envPath(String var, Path fallback)
    {
        String v = System.getenv(var);
        return v != null && !v.isBlank() ? Path.of(v).toAbsolutePath().normalize() : fallback;
    }

    // Resolve p against root. "repo:<path>" resolves against the repo root ($TOKKI_HOME)
    // instead, e.g. for test fixtures; "~/" expands to the home directory.
    private static Path under(Path root, String p)
    {
        if (p.startsWith("repo:"))
        {
            root = envPath("TOKKI_HOME", Path.of("").toAbsolutePath());
            p = p.substring(5);
        }
        Path q = Path.of(p.startsWith("~/") ? System.getProperty("user.home") + p.substring(1) : p);
        return (q.isAbsolute() ? q : root.resolve(q)).normalize();
    }
}
