package org.cgiar.tokki;

import java.text.DecimalFormat;

/**
 * A DecimalFormat that is safe to share between worker threads.
 *
 * java.text.DecimalFormat keeps mutable state while formatting, so one static
 * instance used by several DSSAT worker threads at once can return a garbled
 * string. In the SNX writers that corrupted file names (TOUCAN{tt}.SNX) and
 * values (dates, rates, coordinates) now and then, and DSSAT silently ran a
 * stale or wrong experiment: lost or altered rows with no error logged
 * (found 2026-11-30 in the usa-wheat smoke test, ~1 run in 5 with 4 threads).
 * Each thread gets its own DecimalFormat; the format(...) overloads match
 * DecimalFormat's, so call sites are unchanged.
 */
final class ThreadSafeFormat
{
    private final ThreadLocal<DecimalFormat> local;

    ThreadSafeFormat(String pattern)
    {
        this.local = ThreadLocal.withInitial(() -> new DecimalFormat(pattern));
    }

    String format(long value)
    {
        return local.get().format(value);
    }

    String format(double value)
    {
        return local.get().format(value);
    }

    String format(Object value)
    {
        return local.get().format(value);
    }
}
