"""Authenticated BigQuery client construction."""
from __future__ import annotations

import os

from dotenv import load_dotenv

from ... import paths


def get_client(project: str | None = None, location: str = "US"):
    """Return an authenticated bigquery.Client.

    Auth resolution order (standard Google ADC):
      1. GOOGLE_APPLICATION_CREDENTIALS -> service-account JSON (recommended).
      2. `gcloud auth application-default login` credentials.
    A plain API key does NOT work for BigQuery and is intentionally ignored.
    """
    # GOOGLE_APPLICATION_CREDENTIALS / GOOGLE_CLOUD_PROJECT: the repo .env (gitignored)
    # first, then a .env in or above the working directory. Never commit keys.
    load_dotenv(paths.REPO / ".env")
    load_dotenv()

    # Import here so `--help` and unit tests don't require the SDK installed.
    from google.cloud import bigquery

    creds_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    if creds_path and not os.path.exists(creds_path):
        raise FileNotFoundError(
            f"GOOGLE_APPLICATION_CREDENTIALS points to a missing file: {creds_path}"
        )
    if not creds_path and "GOOGLE_CLOUD_PROJECT" not in os.environ and not project:
        raise RuntimeError(
            "No BigQuery credentials found. Set GOOGLE_APPLICATION_CREDENTIALS to a "
            "service-account JSON in .env (or set GOOGLE_CLOUD_PROJECT), or run "
            "`gcloud auth application-default login`."
        )

    project = project or os.environ.get("GOOGLE_CLOUD_PROJECT")
    return bigquery.Client(project=project, location=location)


def smoke_test(client) -> None:
    """Run a trivial query to confirm credentials + connectivity."""
    rows = list(client.query("SELECT 1 AS ok").result())
    assert rows and rows[0]["ok"] == 1, "smoke test query returned no rows"
