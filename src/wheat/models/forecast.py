"""Produce a one-month MATIF forecast using the latest observed price."""

import argparse
import sqlite3
from datetime import date
from pathlib import Path
from typing import NamedTuple

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH


class MonthlyForecast(NamedTuple):
    month: date
    observed_month: date
    price: float


def forecast_next_month(db_path: Path = DB_PATH) -> MonthlyForecast:
    """Use the final observed monthly price for the following calendar month."""
    prices = load_matif_prices(db_path)
    observed = prices.last_valid_index()
    if observed is None:
        raise ValueError("В базе нет фактических среднемесячных цен MATIF")
    month = (observed.to_period("M") + 1).start_time.date()
    return MonthlyForecast(month, observed.date(), float(prices.at[observed]))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    try:
        forecast = forecast_next_month(args.db)
    except (sqlite3.Error, ValueError) as error:
        parser.error(str(error))

    print(
        f"Прогноз MATIF на {forecast.month:%Y-%m} — {forecast.price:.2f} {TARGET.unit}"
    )
    print(f"Основа прогноза — фактическая цена за {forecast.observed_month:%Y-%m}")
    if forecast.month < date.today().replace(day=1):
        print("Расчёт за прошедший месяц. База заканчивается указанным фактом MATIF.")


if __name__ == "__main__":
    main()
