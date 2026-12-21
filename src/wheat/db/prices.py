"""Read monthly price histories from SQLite."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from wheat.config import TARGET
from wheat.db.schema import DB_PATH


def load_matif_prices(db_path: Path = DB_PATH) -> pd.Series:
    return load_monthly_prices(TARGET.series_id, db_path)


def load_monthly_prices(series_id: str, db_path: Path = DB_PATH) -> pd.Series:
    """Return observed prices on a monthly grid, with missing months left empty."""
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        rows = connection.execute(
            """
            SELECT date, value FROM observations
            WHERE series_id = ? AND is_forecast = 0
            ORDER BY date
            """,
            (series_id,),
        ).fetchall()
    observations = pd.DataFrame(rows, columns=["date", "value"])
    months = pd.to_datetime(observations.pop("date"))
    if not months.dt.is_month_start.all():
        raise ValueError(
            f"{series_id} observations must be dated on the first day of a month"
        )
    return observations.set_index(months)["value"].astype(float).asfreq("MS")
