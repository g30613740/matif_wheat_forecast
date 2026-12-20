"""Persist release-specific WASDE balances and the latest annual values."""

from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from typing import NamedTuple

from wheat.config import SERIES, WASDE_ARCHIVE_URL
from wheat.db.schema import _SCHEMA, _connect, _upsert_series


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
