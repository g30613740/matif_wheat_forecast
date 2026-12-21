"""Produce a flat monthly MATIF forecast using the latest observed price."""

import argparse
import csv
import sqlite3
from datetime import date
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import NamedTuple

import pandas as pd

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH

BASELINE_CSV = Path("data/processed/matif_baseline.csv")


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


def forecast_path(through: date, db_path: Path = DB_PATH) -> list[MonthlyForecast]:
    """Project the last observed price through the requested month, inclusive."""
    if through.day != 1:
        raise ValueError("Укажите конечный месяц датой первого числа")
    first = forecast_next_month(db_path)
    if through < first.month:
        raise ValueError(f"Конечный месяц должен быть не раньше {first.month:%Y-%m}")
    months = pd.date_range(first.month, through, freq="MS")
    return [first._replace(month=month.date()) for month in months]


def write_baseline_csv(forecasts: list[MonthlyForecast], destination: Path) -> None:
    """Write the baseline result without leaving a partial file on failure."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent, mode="w", encoding="utf-8", newline="", delete=False
        ) as output:
            temporary = Path(output.name)
            writer = csv.writer(output)
            writer.writerow(
                ["forecast_month", "price", "unit", "observed_month", "method"]
            )
            writer.writerows(
                (
                    f"{row.month:%Y-%m}",
                    row.price,
                    TARGET.unit,
                    f"{row.observed_month:%Y-%m}",
                    "naive",
                )
                for row in forecasts
            )
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument(
        "--through", metavar="YYYY-MM", help="last forecast month, inclusive"
    )
    parser.add_argument("--output", type=Path, help="forecast CSV destination")
    args = parser.parse_args()
    try:
        if args.through is None:
            forecasts = [forecast_next_month(args.db)]
            destination = args.output
        else:
            forecasts = forecast_path(date.fromisoformat(f"{args.through}-01"), args.db)
            destination = args.output or BASELINE_CSV
        if destination is not None:
            if destination.resolve() == args.db.resolve():
                parser.error("Укажите для CSV путь, отличный от пути базы данных")
            write_baseline_csv(forecasts, destination)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))

    forecast = forecasts[0]
    if args.through is None:
        print(
            f"Прогноз MATIF на {forecast.month:%Y-%m} — {forecast.price:.2f} {TARGET.unit}"
        )
    else:
        print(
            f"Базовая траектория MATIF с {forecast.month:%Y-%m} по {forecasts[-1].month:%Y-%m}"
        )
        print(
            f"Прогнозов — {len(forecasts)}, цена в каждом месяце — {forecast.price:.2f} {TARGET.unit}"
        )
    print(f"Основа прогноза — фактическая цена за {forecast.observed_month:%Y-%m}")
    if forecast.month < date.today().replace(day=1):
        print(
            "Расчёт начинается с прошедшего месяца. База заканчивается указанным фактом MATIF."
        )
    if destination is not None:
        print(f"Файл прогноза — {destination}")


if __name__ == "__main__":
    main()
