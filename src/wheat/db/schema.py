"""DuckDB schema and observation writes."""

from pathlib import Path
from urllib.parse import urlsplit

import duckdb
import numpy as np
import pandas as pd

DB_PATH = Path("data/db/wheat.duckdb")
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
CREATE TABLE IF NOT EXISTS series (
    series_id VARCHAR PRIMARY KEY,
    name VARCHAR NOT NULL,
    unit VARCHAR NOT NULL,
    frequency VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    description VARCHAR
);

CREATE TABLE IF NOT EXISTS observations (
    series_id VARCHAR NOT NULL,
    date DATE NOT NULL,
    value DOUBLE NOT NULL,
    unit VARCHAR NOT NULL,
    is_forecast BOOLEAN NOT NULL,
    source_url VARCHAR NOT NULL,
    loaded_at TIMESTAMP NOT NULL,
    PRIMARY KEY (series_id, date, is_forecast)
);
"""


def _connect(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return duckdb.connect(str(path))


def init_db(db_path: str | Path = DB_PATH) -> None:
    """Create the database file and any missing tables."""
    with _connect(db_path) as connection:
        connection.execute(_SCHEMA)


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
    rows["date"] = _parse_datetime(rows["date"]).dt.date
    rows["loaded_at"] = _parse_datetime(rows["loaded_at"])

    return rows.drop_duplicates(
        subset=["series_id", "date", "is_forecast"], keep="last"
    )


def upsert_observations(df: pd.DataFrame, db_path: str | Path = DB_PATH) -> None:
    """Insert or update a batch, keeping the last row for each key.

    Timestamps are stored in UTC. Naive timestamps are interpreted as UTC.
    """
    rows = _validated_observations(df)
    if rows.empty:
        return

    with _connect(db_path) as connection:
        connection.execute(_SCHEMA)
        connection.register("incoming_observations", rows)
        connection.execute("""
            INSERT INTO observations (
                series_id, date, value, unit, is_forecast, source_url, loaded_at
            )
            SELECT series_id, date, value, unit, is_forecast, source_url, loaded_at
            FROM incoming_observations
            ON CONFLICT (series_id, date, is_forecast) DO UPDATE SET
                value = EXCLUDED.value,
                unit = EXCLUDED.unit,
                source_url = EXCLUDED.source_url,
                loaded_at = EXCLUDED.loaded_at
        """)
