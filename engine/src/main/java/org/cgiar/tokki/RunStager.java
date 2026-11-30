package org.cgiar.tokki;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.Writer;
import java.nio.charset.StandardCharsets;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.time.OffsetDateTime;
import java.util.ArrayList;
import java.util.HexFormat;
import java.util.List;
import java.util.concurrent.TimeUnit;

import org.yaml.snakeyaml.DumperOptions;
import org.yaml.snakeyaml.Yaml;

/**
 * Builds a run's private working directory from a {@link RunPlan}:
 *
 * <pre>
 * runs/&lt;country&gt;/&lt;runId&gt;/
 *   config.resolved.yml   merged config (extends: chain flattened)
 *   manifest.txt          git commit, inputs and calibration files with sha256
 *   dssat/                stock DSSAT copied, then each calibration overlay copied on top
 *   input/                symlinks to the table, soil file, schema and CO2 history
 *   threads/ .temp/ result/   created and filled by the run itself
 * </pre>
 *
 * Every run gets its own directory, so runs for different countries (or regions) can
 * proceed at the same time from one checkout.
 */
public final class RunStager
{
    private RunStager() {}

    public static void stage(RunPlan plan, String tableName, String soilFileName) throws IOException
    {
        Path run = plan.runDir();
        if (Files.exists(run))
            throw new IOException("Run directory already exists: " + run + " (pick another --run-id)");
        Files.createDirectories(run);

        // DSSAT: stock files, then calibration overlays (later directories win)
        Path dssat = run.resolve("dssat");
        Files.createDirectories(dssat);
        List<String> overlaid = new ArrayList<>();
        copyFlat(plan.dssat(), dssat, null);
        for (Path cal : plan.calibration())
            copyFlat(cal, dssat, overlaid);

        // Inputs: symlink rather than copy; the manifest records their checksums
        Path input = run.resolve("input");
        Files.createDirectories(input);
        link(plan.inputs().resolve(tableName + ".jsonl"), input);
        link(plan.inputs().resolve(soilFileName), input);
        link(plan.staticDir().resolve("unit-information.schema.json"), input);
        link(plan.staticDir().resolve("CO2048.csv"), input);

        writeResolvedConfig(plan, run.resolve("config.resolved.yml"));
        writeManifest(plan, run.resolve("manifest.txt"), input, dssat, overlaid);
    }

    private static void copyFlat(Path from, Path to, List<String> record) throws IOException
    {
        if (!Files.isDirectory(from))
            throw new IOException("Directory not found: " + from);
        try (DirectoryStream<Path> files = Files.newDirectoryStream(from))
        {
            for (Path f : files)
            {
                if (!Files.isRegularFile(f) || f.getFileName().toString().startsWith("."))
                    continue;
                Files.copy(f, to.resolve(f.getFileName()), StandardCopyOption.REPLACE_EXISTING,
                        StandardCopyOption.COPY_ATTRIBUTES);
                if (record != null)
                    record.add(f.toString());
            }
        }
    }

    private static void link(Path target, Path dir) throws IOException
    {
        if (!Files.isRegularFile(target))
            throw new IOException("Input file not found: " + target);
        Files.createSymbolicLink(dir.resolve(target.getFileName()), target.toAbsolutePath());
    }

    private static void writeResolvedConfig(RunPlan plan, Path out) throws IOException
    {
        DumperOptions opts = new DumperOptions();
        opts.setDefaultFlowStyle(DumperOptions.FlowStyle.BLOCK);
        try (Writer w = Files.newBufferedWriter(out, StandardCharsets.UTF_8))
        {
            w.write("# Fully merged config for run " + plan.runId() + " (from " + plan.configFile() + ")\n");
            new Yaml(opts).dump(plan.merged(), w);
        }
    }

    private static void writeManifest(RunPlan plan, Path out, Path input, Path dssat, List<String> overlaid)
            throws IOException
    {
        StringBuilder m = new StringBuilder();
        m.append("run_id: ").append(plan.runId()).append('\n');
        m.append("started: ").append(OffsetDateTime.now()).append('\n');
        m.append("config: ").append(plan.configFile()).append('\n');
        m.append("git_commit: ").append(git(plan.repoRoot(), "rev-parse", "HEAD")).append('\n');
        String dirty = git(plan.repoRoot(), "status", "--porcelain", "--untracked-files=no");
        m.append("git_dirty: ").append(dirty.isEmpty() ? "no" : "yes").append('\n');
        m.append("dssat_stock: ").append(plan.dssat()).append('\n');
        File[] wth = plan.weather().toFile().listFiles((d, n) -> n.endsWith(".WTH"));
        m.append("weather: ").append(plan.weather()).append("  (").append(wth == null ? 0 : wth.length)
                .append(" .WTH files)\n");
        m.append("\n# sha256  file\n");
        try (DirectoryStream<Path> files = Files.newDirectoryStream(input))
        {
            for (Path f : files)
                m.append(sha256(f)).append("  input/").append(f.getFileName())
                        .append(" -> ").append(Files.readSymbolicLink(f)).append('\n');
        }
        for (String o : overlaid)
        {
            Path f = dssat.resolve(Path.of(o).getFileName());
            m.append(sha256(f)).append("  dssat/").append(f.getFileName()).append("  (overlay from ")
                    .append(o).append(")\n");
        }
        m.append(sha256(dssat.resolve("DSCSM048.EXE"))).append("  dssat/DSCSM048.EXE\n");
        Files.writeString(out, m.toString());
    }

    private static String sha256(Path f) throws IOException
    {
        try (InputStream in = Files.newInputStream(f))
        {
            MessageDigest md = MessageDigest.getInstance("SHA-256");
            byte[] buf = new byte[1 << 16];
            for (int n; (n = in.read(buf)) > 0; )
                md.update(buf, 0, n);
            return HexFormat.of().formatHex(md.digest());
        }
        catch (NoSuchAlgorithmException e)
        {
            throw new IOException(e);
        }
    }

    private static String git(Path repo, String... args)
    {
        try
        {
            List<String> cmd = new ArrayList<>(List.of("git", "-C", repo.toString()));
            cmd.addAll(List.of(args));
            Process p = new ProcessBuilder(cmd).redirectErrorStream(true).start();
            String out = new String(p.getInputStream().readAllBytes(), StandardCharsets.UTF_8).trim();
            if (!p.waitFor(10, TimeUnit.SECONDS) || p.exitValue() != 0)
                return "unknown";
            return out;
        }
        catch (IOException | InterruptedException e)
        {
            return "unknown";
        }
    }
}
