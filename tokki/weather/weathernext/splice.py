"""Splice the historical (analysis) daily series with the forecast daily series."""
from __future__ import annotations

from datetime import timedelta

import pandas as pd


def _assert_continuous(dates) -> None:
    if dates:
        expected = {dates[0] + timedelta(days=i)
                    for i in range((dates[-1] - dates[0]).days + 1)}
        missing = sorted(expected - set(dates))
        if missing:
            raise ValueError(
                f"weather record has {len(missing)} gap day(s), first={missing[0]}; "
                "DSSAT requires a continuous daily series")


def splice(history: pd.DataFrame, forecast: pd.DataFrame) -> pd.DataFrame:
    """Concatenate history + forecast into one gap-free daily record.

    On the boundary day (present in both) the historical/analysis value wins.
    Raises ValueError if the resulting date index has any gaps, since DSSAT
    cannot tolerate missing days in a weather file.
    """
    h = history.assign(source="history")
    f = forecast.assign(source="forecast")
    combined = pd.concat([h, f], ignore_index=True)
    # history first -> keep='first' prefers the analysis on the overlap day.
    combined = (combined.drop_duplicates(subset="date", keep="first")
                        .sort_values("date").reset_index(drop=True))
    _assert_continuous(list(combined["date"]))
    return combined


def append_tier(base: pd.DataFrame, tier: pd.DataFrame, label: str) -> pd.DataFrame:
    """Append a lower-priority tier (e.g. seasonal) after `base`.

    `base` keeps its rows on any overlap; the result must stay gap-free.
    """
    t = tier.assign(source=label)
    combined = pd.concat([base, t], ignore_index=True)
    combined = (combined.drop_duplicates(subset="date", keep="first")
                        .sort_values("date").reset_index(drop=True))
    _assert_continuous(list(combined["date"]))
    return combined


def seam_date(spliced: pd.DataFrame):
    """First forecast-sourced date (the history->forecast transition), or None."""
    fc = spliced.loc[spliced["source"] == "forecast", "date"]
    return fc.iloc[0] if len(fc) else None
