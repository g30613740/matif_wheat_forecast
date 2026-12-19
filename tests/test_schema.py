import sqlite3
from contextlib import closing
from datetime import date, datetime

import pandas as pd
import pytest

from wheat.db.schema import init_db, upsert_observations


@pytest.fixture
def observation():
    return {
        "series_id": "matif_wheat",
        "date": date(2026, 1, 1),
        "value": 200.0,
        "unit": "USD/t",
        "is_forecast": False,
        "source_url": "file:///data/support_data.xlsx",
        "loaded_at": datetime(2026, 2, 1),
    }


def test_init_db_preserves_existing_tables(tmp_path):
    db_path = tmp_path / "db" / "wheat.sqlite3"
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as connection, connection:
        connection.execute("""
            INSERT INTO series VALUES
                ('matif_wheat', 'MATIF wheat price', 'USD/t', 'monthly', 'target', NULL)
        """)

    init_db(db_path)

    with closing(sqlite3.connect(db_path)) as connection:
        tables = connection.execute("""
            SELECT name FROM sqlite_schema WHERE type = 'table' ORDER BY name
        """).fetchall()
        assert tables == [
            ("observations",),
            ("series",),
        ]
        assert connection.execute("SELECT series_id FROM series").fetchall() == [
            ("matif_wheat",),
        ]
        columns = connection.execute("PRAGMA table_info('observations')").fetchall()
        assert [(column[1], column[2], column[3], column[5]) for column in columns] == [
            ("series_id", "TEXT", 1, 1),
            ("date", "TEXT", 1, 2),
            ("value", "REAL", 1, 0),
            ("unit", "TEXT", 1, 0),
            ("is_forecast", "INTEGER", 1, 3),
            ("source_url", "TEXT", 1, 0),
            ("loaded_at", "TEXT", 1, 0),
        ]


def test_upsert_updates_fact_and_preserves_forecast(tmp_path, observation):
    db_path = tmp_path / "wheat.sqlite3"
    forecast = dict(observation, value=220.0, is_forecast=True)
    upsert_observations(pd.DataFrame([observation, forecast]), db_path)

    correction = dict(
        observation,
        date="2026-01-01",
        value=210.0,
        source_url="https://example.org/correction",
        loaded_at="2026-02-02T03:00:00.123456+03:00",
    )
    upsert_observations(pd.DataFrame([observation, correction]), db_path)
    upsert_observations(pd.DataFrame([correction]), db_path)

    with closing(sqlite3.connect(db_path)) as connection:
        rows = connection.execute("""
            SELECT date, is_forecast, value, unit, source_url, loaded_at
            FROM observations ORDER BY is_forecast
        """).fetchall()

    assert rows == [
        (
            "2026-01-01",
            0,
            210.0,
            "USD/t",
            correction["source_url"],
            "2026-02-02 00:00:00.123456",
        ),
        (
            "2026-01-01",
            1,
            220.0,
            "USD/t",
            forecast["source_url"],
            "2026-02-01 00:00:00.000000",
        ),
    ]


def test_upsert_rejects_missing_or_invalid_fields(tmp_path, observation):
    db_path = tmp_path / "wheat.sqlite3"
    init_db(db_path)

    with pytest.raises(ValueError, match="loaded_at"):
        upsert_observations(
            pd.DataFrame([observation]).drop(columns="loaded_at"), db_path
        )

    invalid_values = {
        "series_id": " ",
        "date": "2026-02-30",
        "value": float("inf"),
        "unit": None,
        "is_forecast": "false",
        "source_url": "unlinked source",
        "loaded_at": pd.NaT,
    }
    for column, value in invalid_values.items():
        invalid_row = dict(observation, **{column: value})
        with pytest.raises(ValueError, match=column):
            upsert_observations(pd.DataFrame([observation, invalid_row]), db_path)

    invalid_columns = (
        pd.array([pd.NA], dtype="Float64"),
        pd.to_datetime([observation["date"]]),
    )
    for values in invalid_columns:
        invalid_batch = pd.DataFrame([observation]).assign(value=values)
        with pytest.raises(ValueError, match="value"):
            upsert_observations(invalid_batch, db_path)

    with closing(sqlite3.connect(db_path)) as connection:
        assert connection.execute("SELECT count(*) FROM observations").fetchone() == (
            0,
        )
