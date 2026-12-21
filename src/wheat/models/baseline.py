"""Evaluate the one-month MATIF forecast that repeats the previous month's price."""

import argparse
import sqlite3
from collections.abc import Iterable
from datetime import date
from math import sqrt
from pathlib import Path
from statistics import mean
from typing import NamedTuple

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH


class Prediction(NamedTuple):
    month: str
    actual: float
    predicted: float


def previous_month_backtest(
    db_path: Path = DB_PATH, *, start: date = date.min
) -> list[Prediction]:
    """Return ordered predictions for adjacent months with observed prices."""
    prices = load_matif_prices(db_path)
    pairs = prices.to_frame("actual").assign(predicted=prices.shift()).dropna()
    return [
        Prediction(month.date().isoformat(), actual, predicted)
        for month, actual, predicted in pairs.itertuples()
        if month.date() >= start
    ]


def error_metrics(errors: Iterable[float]) -> tuple[float, float]:
    """Return mean absolute error and root mean squared error."""
    values = list(errors)
    return mean(abs(error) for error in values), sqrt(
        mean(error**2 for error in values)
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--start", type=date.fromisoformat, default=date.min)
    args = parser.parse_args()
    try:
        predictions = previous_month_backtest(args.db, start=args.start)
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot read MATIF observations from {args.db}: {error}")
    if not predictions:
        parser.error(
            "No adjacent months with observed MATIF prices in the selected range"
        )

    mae, rmse = error_metrics(row.actual - row.predicted for row in predictions)
    print(
        f"MATIF, one-month forecast, {predictions[0].month} to {predictions[-1].month}"
    )
    print(f"Months: {len(predictions)}")
    print(f"MAE = {mae:.2f} {TARGET.unit}")
    print(f"RMSE = {rmse:.2f} {TARGET.unit}")


if __name__ == "__main__":
    main()
