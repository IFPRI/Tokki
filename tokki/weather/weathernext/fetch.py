"""BigQuery point extraction of WeatherNext 2 ensemble-mean 6-hourly data.

The table is nested: each row is (init_time, geography, forecast[]) where
forecast[] is a repeated record with .time (valid time), .hours (lead), and the
surface variables directly underneath. It is DAY-partitioned on init_time and
clustered on geography.

Cost & correctness rules baked in here:
  * Filter init_time with a static literal or scalar PARAMETER only — never a
    subquery, or partition pruning is lost (full-table scan = terabytes).
  * Constrain geography with ST_DWITHIN(point, small radius) so clustering prunes.
  * Every job carries maximum_bytes_billed as a hard safety cap.
  * There is no lead-0 analysis; the shortest lead (history_lead_hours, 6h) is the
    best past estimate. Forecast uses a single init's full lead range.
"""
from __future__ import annotations

import os
from datetime import date, datetime, time, timedelta, timezone

import pandas as pd

# Grid cells are 0.25°; ~20 km comfortably captures the nearest cell for a lookup,
# ~14 km isolates a single cell once we know its centre.
_LOOKUP_RADIUS_M = 20000
_CELL_RADIUS_M = 14000


def _project(bq: dict) -> str:
    """Project id from the config, else $GOOGLE_CLOUD_PROJECT (see auth.get_client)."""
    p = bq.get("project") or os.environ.get("GOOGLE_CLOUD_PROJECT")
    if not p:
        raise RuntimeError("set bigquery.project in the config or GOOGLE_CLOUD_PROJECT in .env")
    return p


def _fq(bq: dict) -> str:
    return f"`{_project(bq)}.{bq['dataset']}.{bq['table']}`"


def _ts(d: date, t: time = time()) -> datetime:
    return datetime.combine(d, t, tzinfo=timezone.utc)


def _var_selects(schema: dict, include_wind: bool) -> str:
    v = schema["vars"]
    cols = [
        f"f.`{v['t2m']}` AS t2m",
        f"f.`{v['precip']}` AS precip",
    ]
    if include_wind:
        cols += [f"f.`{v['u10']}` AS u10", f"f.`{v['v10']}` AS v10"]
    return ",\n           ".join(cols)


# BigQuery checks maximum_bytes_billed against a PRE-SCAN estimate that ignores
# geography-cluster pruning (~15 GB/day for 4 vars). Actual billing after pruning
# is ~100x lower. So the cap must scale with that estimate to avoid rejecting
# legitimate long-season queries; it is a runaway backstop, not the real cost.
_EST_GB_PER_PARTITION_DAY = 20.0


def _job_config(cfg, params, cap_gb: float):
    from google.cloud import bigquery

    ceiling = cfg.bigquery.get("max_gb_billed")  # optional user hard ceiling
    if ceiling is not None:
        cap_gb = min(cap_gb, float(ceiling))
    return bigquery.QueryJobConfig(
        query_parameters=params,
        maximum_bytes_billed=int(cap_gb * 1_000_000_000),
    )


def _run(client, cfg, sql: str, params, include_wind: bool, cap_gb: float) -> pd.DataFrame:
    df = client.query(sql, job_config=_job_config(cfg, params, cap_gb)).result() \
               .to_dataframe(create_bqstorage_client=False)
    if not include_wind:
        df["u10"] = 0.0
        df["v10"] = 0.0
    if not df.empty:
        df["valid_time"] = pd.to_datetime(df["valid_time"], utc=True)
        df = df.sort_values("valid_time").reset_index(drop=True)
    return df


def nearest_cell(client, cfg, lat: float, lon: float, probe_day: date) -> tuple[float, float]:
    """Return the (lon, lat) centre of the grid cell nearest the site.

    Reads only the geography column on a single (static) day partition with a
    clustered ST_DWITHIN filter — a few tens of MB.
    """
    from google.cloud import bigquery

    s = cfg.schema
    sql = f"""
    SELECT ST_X(t.`{s['geography']}`) AS glon, ST_Y(t.`{s['geography']}`) AS glat
    FROM {_fq(cfg.bigquery)} t
    WHERE t.`{s['init_time']}` >= @d0 AND t.`{s['init_time']}` < @d1
      AND ST_DWITHIN(t.`{s['geography']}`, ST_GEOGPOINT(@lon, @lat), {_LOOKUP_RADIUS_M})
    ORDER BY ST_DISTANCE(t.`{s['geography']}`, ST_GEOGPOINT(@lon, @lat))
    LIMIT 1
    """
    params = [
        bigquery.ScalarQueryParameter("lon", "FLOAT64", lon),
        bigquery.ScalarQueryParameter("lat", "FLOAT64", lat),
        bigquery.ScalarQueryParameter("d0", "TIMESTAMP", _ts(probe_day)),
        bigquery.ScalarQueryParameter("d1", "TIMESTAMP", _ts(probe_day + timedelta(days=1))),
    ]
    rows = list(client.query(sql, job_config=_job_config(cfg, params, cap_gb=5)).result())
    if not rows:
        raise RuntimeError(f"no WeatherNext grid cell within "
                           f"{_LOOKUP_RADIUS_M/1000:.0f} km of ({lat}, {lon})")
    return float(rows[0]["glon"]), float(rows[0]["glat"])


def latest_partition_day(client, cfg, as_of: date) -> date:
    """Most recent init_time DAY on/before as_of, via free PARTITIONS metadata."""
    ds, tbl = cfg.bigquery["dataset"], cfg.bigquery["table"]
    sql = f"""
    SELECT MAX(partition_id) AS pid
    FROM `{_project(cfg.bigquery)}.{ds}.INFORMATION_SCHEMA.PARTITIONS`
    WHERE table_name = '{tbl}' AND partition_id != '__NULL__'
      AND partition_id <= '{as_of.strftime('%Y%m%d')}'
    """
    rows = list(client.query(sql, job_config=_job_config(cfg, [], cap_gb=2)).result())
    pid = rows[0]["pid"] if rows else None
    if not pid:
        raise RuntimeError("no partitions found on/before as_of")
    return datetime.strptime(pid, "%Y%m%d").date()


def history(client, cfg, glon: float, glat: float,
            start: date, end: date) -> pd.DataFrame:
    """Shortest-lead (nowcast) series with valid time in [start 00Z, end 00Z).

    init_time is filtered with a 1-day pad (partition pruning) and the exact
    window is applied on the valid time f.time.
    """
    from google.cloud import bigquery

    s = cfg.schema
    include_wind = bool(cfg.run.get("include_wind", True))
    lead = int(s.get("history_lead_hours", 6))
    fa, ft, fh = s["forecast_array"], s["forecast_time"], s["forecast_hours"]
    sql = f"""
    SELECT f.`{ft}` AS valid_time,
           {_var_selects(s, include_wind)}
    FROM {_fq(cfg.bigquery)} t, UNNEST(t.`{fa}`) AS f
    WHERE t.`{s['init_time']}` >= @init_lo AND t.`{s['init_time']}` < @init_hi
      AND f.`{fh}` = @lead
      AND f.`{ft}` >= @start AND f.`{ft}` < @end
      AND ST_DWITHIN(t.`{s['geography']}`, ST_GEOGPOINT(@glon, @glat), {_CELL_RADIUS_M})
    ORDER BY valid_time
    """
    params = [
        bigquery.ScalarQueryParameter("glon", "FLOAT64", glon),
        bigquery.ScalarQueryParameter("glat", "FLOAT64", glat),
        bigquery.ScalarQueryParameter("lead", "INT64", lead),
        # init pad: an init at (start-lead) produces a valid time at `start`.
        bigquery.ScalarQueryParameter("init_lo", "TIMESTAMP", _ts(start) - timedelta(hours=lead)),
        bigquery.ScalarQueryParameter("init_hi", "TIMESTAMP", _ts(end)),
        bigquery.ScalarQueryParameter("start", "TIMESTAMP", _ts(start)),
        bigquery.ScalarQueryParameter("end", "TIMESTAMP", _ts(end)),
    ]
    # Cap scales with the partition span (BigQuery's estimate ignores pruning).
    n_days = max(1, (end - start).days + 1)
    cap_gb = max(40.0, n_days * _EST_GB_PER_PARTITION_DAY * 1.5)
    return _run(client, cfg, sql, params, include_wind, cap_gb)


def latest_init_time(client, cfg, latest_day: date) -> datetime:
    """Exact MAX(init_time) within a single (static) partition day."""
    from google.cloud import bigquery

    s = cfg.schema
    sql = f"""
    SELECT MAX(t.`{s['init_time']}`) AS init_time
    FROM {_fq(cfg.bigquery)} t
    WHERE t.`{s['init_time']}` >= @d0 AND t.`{s['init_time']}` < @d1
    """
    params = [
        bigquery.ScalarQueryParameter("d0", "TIMESTAMP", _ts(latest_day)),
        bigquery.ScalarQueryParameter("d1", "TIMESTAMP", _ts(latest_day + timedelta(days=1))),
    ]
    rows = list(client.query(sql, job_config=_job_config(cfg, params, cap_gb=10)).result())
    if not rows or rows[0]["init_time"] is None:
        raise RuntimeError(f"no init_time in partition {latest_day}")
    return rows[0]["init_time"]


def forecast(client, cfg, glon: float, glat: float,
             init_time: datetime, end: date) -> pd.DataFrame:
    """All lead steps from a single init_time out to `end` 00Z (one partition)."""
    from google.cloud import bigquery

    s = cfg.schema
    include_wind = bool(cfg.run.get("include_wind", True))
    fa, ft = s["forecast_array"], s["forecast_time"]
    sql = f"""
    SELECT f.`{ft}` AS valid_time,
           {_var_selects(s, include_wind)}
    FROM {_fq(cfg.bigquery)} t, UNNEST(t.`{fa}`) AS f
    WHERE t.`{s['init_time']}` = @init
      AND f.`{ft}` <= @end
      AND ST_DWITHIN(t.`{s['geography']}`, ST_GEOGPOINT(@glon, @glat), {_CELL_RADIUS_M})
    ORDER BY valid_time
    """
    params = [
        bigquery.ScalarQueryParameter("glon", "FLOAT64", glon),
        bigquery.ScalarQueryParameter("glat", "FLOAT64", glat),
        bigquery.ScalarQueryParameter("init", "TIMESTAMP", init_time),
        bigquery.ScalarQueryParameter("end", "TIMESTAMP", _ts(end)),
    ]
    return _run(client, cfg, sql, params, include_wind, cap_gb=60.0)
