"""Evaluate the one-month MATIF forecast that repeats the previous month's price."""

import argparse
import sqlite3
from contextlib import closing
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import mean
from typing import NamedTuple

from wheat.config import TARGET
from wheat.db.schema import DB_PATH


class Prediction(NamedTuple):
    month: str
    actual: float
    predicted: float


def previous_month_backtest(
    db_path: Path = DB_PATH, *, start: date = date.min
) -> list[Prediction]:
    """Return ordered predictions for adjacent months with observed prices."""
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        rows = connection.execute(
            """
            SELECT target.date, target.value, previous.value
            FROM observations AS target
            JOIN observations AS previous
              ON previous.series_id = target.series_id
             AND previous.date = date(target.date, '-1 month')
             AND previous.is_forecast = 0
            WHERE target.series_id = ? AND target.is_forecast = 0 AND target.date >= ?
            ORDER BY target.date
            """,
            (TARGET.series_id, start.isoformat()),
        )
        return [Prediction(*row) for row in rows]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--start", type=date.fromisoformat, default=date.min)
    args = parser.parse_args()
    try:
        predictions = previous_month_backtest(args.db, start=args.start)
    except sqlite3.Error as error:
        parser.error(f"Cannot read MATIF observations from {args.db}: {error}")
    if not predictions:
        parser.error(
            "No adjacent months with observed MATIF prices in the selected range"
        )

    errors = [row.actual - row.predicted for row in predictions]
    mae = mean(abs(error) for error in errors)
    rmse = sqrt(mean(error**2 for error in errors))
    print(
        f"MATIF, one-month forecast, {predictions[0].month} to {predictions[-1].month}"
    )
    print(f"Months: {len(predictions)}")
    print(f"MAE = {mae:.2f} {TARGET.unit}")
    print(f"RMSE = {rmse:.2f} {TARGET.unit}")


if __name__ == "__main__":
    main()
