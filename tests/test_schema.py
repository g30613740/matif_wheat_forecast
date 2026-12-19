from datetime import date, datetime

import duckdb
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
    db_path = tmp_path / "db" / "wheat.duckdb"
    init_db(db_path)
    with duckdb.connect(str(db_path)) as connection:
        connection.execute("""
            INSERT INTO series VALUES
                ('matif_wheat', 'MATIF wheat price', 'USD/t', 'monthly', 'target', NULL)
        """)

    init_db(db_path)

    with duckdb.connect(str(db_path), read_only=True) as connection:
        assert connection.execute("SHOW TABLES").fetchall() == [
            ("observations",),
            ("series",),
        ]
        assert connection.execute("SELECT series_id FROM series").fetchall() == [
            ("matif_wheat",),
        ]
        columns = connection.execute("PRAGMA table_info('observations')").fetchall()
        assert [(column[1], column[2], column[5]) for column in columns] == [
            ("series_id", "VARCHAR", True),
            ("date", "DATE", True),
            ("value", "DOUBLE", False),
            ("unit", "VARCHAR", False),
            ("is_forecast", "BOOLEAN", True),
            ("source_url", "VARCHAR", False),
            ("loaded_at", "TIMESTAMP", False),
        ]


def test_upsert_updates_fact_and_preserves_forecast(tmp_path, observation):
    db_path = tmp_path / "wheat.duckdb"
    forecast = dict(observation, value=220.0, is_forecast=True)
    upsert_observations(pd.DataFrame([observation, forecast]), db_path)

    correction = dict(
        observation,
        date="2026-01-01",
        value=210.0,
        source_url="https://example.org/correction",
        loaded_at="2026-02-02T03:00:00+03:00",
    )
    upsert_observations(pd.DataFrame([observation, correction]), db_path)
    upsert_observations(pd.DataFrame([correction]), db_path)

    with duckdb.connect(str(db_path), read_only=True) as connection:
        rows = connection.execute("""
            SELECT is_forecast, value, unit, source_url, loaded_at
            FROM observations ORDER BY is_forecast
        """).fetchall()

    assert rows == [
        (False, 210.0, "USD/t", correction["source_url"], datetime(2026, 2, 2)),
        (True, 220.0, "USD/t", forecast["source_url"], forecast["loaded_at"]),
    ]


def test_upsert_rejects_missing_or_invalid_fields(tmp_path, observation):
    db_path = tmp_path / "wheat.duckdb"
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

    with duckdb.connect(str(db_path), read_only=True) as connection:
        assert connection.execute("SELECT count(*) FROM observations").fetchone() == (
            0,
        )
