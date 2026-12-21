"""Persist release-specific WASDE balances and the latest annual values."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from wheat.config import SERIES, WASDE_ARCHIVE_URL
from wheat.db.schema import _SCHEMA, DB_PATH, _connect, _upsert_series


class Vintage(NamedTuple):
    series_id: str
    crop_year: int
    issued_on: str
    status: str
    ending_stocks_mmt: float
    domestic_use_mmt: float
    source_url: str
    loaded_at: str


_SCHEMA_WASDE = """
CREATE TABLE IF NOT EXISTS wasde_releases (
    series_id TEXT NOT NULL,
    crop_year INTEGER NOT NULL,
    issued_on TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('actual', 'estimated', 'projected')),
    ending_stocks_mmt REAL NOT NULL CHECK (ending_stocks_mmt >= 0),
    domestic_use_mmt REAL NOT NULL CHECK (domestic_use_mmt > 0),
    source_url TEXT NOT NULL,
    loaded_at TEXT NOT NULL,
    PRIMARY KEY (series_id, crop_year, issued_on)
);
"""


def load_latest_season_ratios(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Return the newest season in each commodity's individual WASDE release."""
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    columns = ["issued_on", "series_id", "ratio"]
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        if not connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'wasde_releases'"
        ).fetchone():
            return pd.DataFrame(columns=columns)
        rows = connection.execute("""
            SELECT issued_on, series_id, ratio
            FROM (
                SELECT issued_on, series_id,
                       100.0 * ending_stocks_mmt / domestic_use_mmt AS ratio,
                       row_number() OVER (
                           PARTITION BY issued_on, series_id ORDER BY crop_year DESC
                       ) AS recency
                FROM wasde_releases
            )
            WHERE recency = 1
            ORDER BY issued_on, series_id
            """).fetchall()
    return pd.DataFrame(rows, columns=columns)


def load_wheat_revisions(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Compare the newest common season in adjacent months' wheat reports."""
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        rows = connection.execute("""
            WITH wheat AS (
                SELECT crop_year, issued_on, status,
                       100.0 * ending_stocks_mmt / domestic_use_mmt AS ratio
                FROM wasde_releases
                WHERE series_id = 'wheat_stocks_to_use'
            ), monthly AS (
                SELECT date(issued_on, 'start of month') AS month,
                       max(issued_on) AS issued_on
                FROM wheat
                GROUP BY month
            ), revisions AS (
                SELECT date(latest.month, '+1 month') AS forecast_month,
                       latest.issued_on AS issued_on, earlier.issued_on AS previous_issued_on,
                       current.crop_year, current.ratio,
                       current.ratio - previous.ratio AS revision,
                       row_number() OVER (
                           PARTITION BY latest.month ORDER BY current.crop_year DESC
                       ) AS recency
                FROM monthly AS latest
                JOIN monthly AS earlier ON earlier.month = date(latest.month, '-1 month')
                JOIN wheat AS current ON current.issued_on = latest.issued_on
                JOIN wheat AS previous ON previous.issued_on = earlier.issued_on
                    AND previous.crop_year = current.crop_year
                WHERE current.status <> 'actual' AND previous.status <> 'actual'
            )
            SELECT forecast_month, issued_on, previous_issued_on, crop_year, ratio, revision
            FROM revisions
            WHERE recency = 1
            ORDER BY forecast_month
            """).fetchall()
    revisions = pd.DataFrame(
        rows,
        columns=[
            "forecast_month",
            "issued_on",
            "previous_issued_on",
            "crop_year",
            "ratio",
            "revision",
        ],
    )
    return revisions.set_index(pd.to_datetime(revisions.pop("forecast_month")))


def store_wasde(vintages: Iterable[Vintage], db_path: Path) -> None:
    """Store revisions and refresh the latest value per crop year and status group."""
    with closing(_connect(db_path)) as connection, connection:
        connection.executescript(_SCHEMA + _SCHEMA_WASDE)
        _upsert_series(
            connection,
            (series for series in SERIES if series.source == WASDE_ARCHIVE_URL),
        )
        connection.executemany(
            """
            INSERT INTO wasde_releases (
                series_id, crop_year, issued_on, status, ending_stocks_mmt,
                domestic_use_mmt, source_url, loaded_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (series_id, crop_year, issued_on) DO UPDATE SET
                status = EXCLUDED.status,
                ending_stocks_mmt = EXCLUDED.ending_stocks_mmt,
                domestic_use_mmt = EXCLUDED.domestic_use_mmt,
                source_url = EXCLUDED.source_url,
                loaded_at = EXCLUDED.loaded_at
            """,
            vintages,
        )
        connection.execute("""
            INSERT INTO observations (
                series_id, date, value, unit, is_forecast, source_url, loaded_at
            )
            SELECT series_id, printf('%04d-01-01', crop_year),
                   100.0 * ending_stocks_mmt / domestic_use_mmt, '%',
                   status = 'projected', source_url, loaded_at
            FROM (
                SELECT *, row_number() OVER (
                    PARTITION BY series_id, crop_year, status = 'projected'
                    ORDER BY issued_on DESC
                ) AS recent_rank
                FROM wasde_releases
            )
            WHERE recent_rank = 1
            ON CONFLICT (series_id, date, is_forecast) DO UPDATE SET
                value = EXCLUDED.value,
                unit = EXCLUDED.unit,
                source_url = EXCLUDED.source_url,
                loaded_at = EXCLUDED.loaded_at
        """)
