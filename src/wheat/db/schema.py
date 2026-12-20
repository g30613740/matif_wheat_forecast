"""SQLite schema and observation writes."""

import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
import pandas as pd

from wheat.config import Series

DB_PATH = Path("data/db/wheat.sqlite3")
OBSERVATION_COLUMNS = (
    "series_id",
    "date",
    "value",
    "unit",
    "is_forecast",
    "source_url",
    "loaded_at",
)

_SCHEMA = """
BEGIN;
CREATE TABLE IF NOT EXISTS series (
    series_id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    unit TEXT NOT NULL,
    frequency TEXT NOT NULL,
    category TEXT NOT NULL,
    description TEXT
);

CREATE TABLE IF NOT EXISTS observations (
    series_id TEXT NOT NULL,
    date TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT NOT NULL,
    is_forecast INTEGER NOT NULL CHECK (is_forecast IN (0, 1)),
    source_url TEXT NOT NULL,
    loaded_at TEXT NOT NULL,
    PRIMARY KEY (series_id, date, is_forecast)
);
COMMIT;
"""


def _connect(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return sqlite3.connect(path)


def init_db(db_path: str | Path = DB_PATH) -> None:
    """Create the database file and any missing tables."""
    with closing(_connect(db_path)) as connection:
        connection.executescript(_SCHEMA)


def _parse_datetime(values: pd.Series) -> pd.Series:
    parsed = pd.to_datetime(values, format="ISO8601", utc=True, errors="coerce")
    if parsed.isna().any():
        raise ValueError(f"{values.name} must contain valid dates or timestamps")
    return parsed.dt.tz_localize(None)


def _is_source_url(value: str) -> bool:
    if any(character.isspace() for character in value):
        return False
    try:
        url = urlsplit(value)
        if url.scheme == "file":
            return url.path.startswith("/")
        return url.scheme in ("http", "https") and bool(url.hostname)
    except ValueError:
        return False


def _validated_observations(df: pd.DataFrame) -> pd.DataFrame:
    missing = [column for column in OBSERVATION_COLUMNS if column not in df.columns]
    if missing:
        raise ValueError(f"Missing observation columns: {', '.join(missing)}")

    rows = df.loc[:, list(OBSERVATION_COLUMNS)].copy()
    for column in ("series_id", "unit", "source_url"):
        nonblank = rows[column].map(
            lambda value: isinstance(value, str) and bool(value.strip())
        )
        if not nonblank.all():
            raise ValueError(f"{column} must contain non-empty strings")
    if not rows["source_url"].map(_is_source_url).all():
        raise ValueError("source_url must contain HTTP, HTTPS, or absolute file URLs")
    boolean_flags = rows["is_forecast"].map(
        lambda flag: isinstance(flag, (bool, np.bool_))
    )
    if not boolean_flags.all():
        raise ValueError("is_forecast must contain boolean values")
    rows["is_forecast"] = rows["is_forecast"].astype(bool)

    values = pd.to_numeric(rows["value"].astype(object), errors="coerce")
    if pd.api.types.is_complex_dtype(values):
        raise ValueError("value must contain finite real numbers")
    values = values.to_numpy(dtype=float, na_value=np.nan)
    if not np.isfinite(values).all():
        raise ValueError("value must contain finite real numbers")
    rows["value"] = values
    rows["date"] = _parse_datetime(rows["date"]).dt.strftime("%Y-%m-%d")
    rows["loaded_at"] = _parse_datetime(rows["loaded_at"]).dt.strftime(
        "%Y-%m-%d %H:%M:%S.%f"
    )

    return rows.drop_duplicates(
        subset=["series_id", "date", "is_forecast"], keep="last"
    )


def _upsert_series(
    connection: sqlite3.Connection, series_metadata: Iterable[Series]
) -> None:
    connection.executemany(
        """
        INSERT INTO series (series_id, name, unit, frequency, category, description)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT (series_id) DO UPDATE SET
            name = EXCLUDED.name,
            unit = EXCLUDED.unit,
            frequency = EXCLUDED.frequency,
            category = EXCLUDED.category,
            description = EXCLUDED.description
        """,
        (
            (
                series.series_id,
                series.name,
                series.unit,
                series.frequency,
                series.category,
                series.description,
            )
            for series in series_metadata
        ),
    )


def upsert_observations(
    df: pd.DataFrame,
    db_path: str | Path = DB_PATH,
    *,
    series_metadata: Iterable[Series] = (),
) -> None:
    """Insert or update a batch, keeping the last row for each key.

    Dates and UTC timestamps are stored as ISO text. Naive timestamps are
    interpreted as UTC. Optional series metadata is written in the same transaction.
    """
    rows = _validated_observations(df)
    if rows.empty:
        return

    with closing(_connect(db_path)) as connection, connection:
        connection.executescript(_SCHEMA)
        _upsert_series(connection, series_metadata)
        connection.executemany(
            """
            INSERT INTO observations (
                series_id, date, value, unit, is_forecast, source_url, loaded_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (series_id, date, is_forecast) DO UPDATE SET
                value = EXCLUDED.value,
                unit = EXCLUDED.unit,
                source_url = EXCLUDED.source_url,
                loaded_at = EXCLUDED.loaded_at
            """,
            rows.itertuples(index=False, name=None),
        )
