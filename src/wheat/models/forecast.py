"""Produce a flat MATIF forecast and a calendar-year price average."""

import argparse
import csv
import sqlite3
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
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


class AnnualAverage(NamedTuple):
    year: int
    observed_month: date
    price: Decimal
    actual_months: int
    forecast_months: int


def forecast_next_month(db_path: Path = DB_PATH) -> MonthlyForecast:
    """Use the final observed monthly price for the following calendar month."""
    return next_month_from_prices(load_matif_prices(db_path))


def next_month_from_prices(prices: pd.Series) -> MonthlyForecast:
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


def annual_average(
    year: int,
    db_path: Path = DB_PATH,
    *,
    forecast_prices: Mapping[date, Decimal] | None = None,
) -> AnnualAverage:
    """Average actuals and the supplied forecasts, defaulting to the naive price."""
    prices = load_matif_prices(db_path)
    first = next_month_from_prices(prices)
    months = pd.date_range(date(year, 1, 1), periods=12, freq="MS")
    actuals = prices.reindex(months[months < pd.Timestamp(first.month)])
    missing = actuals[actuals.isna()]
    if not missing.empty:
        labels = ", ".join(missing.index.strftime("%Y-%m"))
        raise ValueError(f"Нет фактических цен MATIF за месяцы: {labels}")

    future = months[months >= pd.Timestamp(first.month)].date
    actual_total = sum((Decimal(str(price)) for price in actuals), Decimal(0))
    if forecast_prices is None:
        forecast_total = len(future) * Decimal(str(first.price))
    else:
        missing_months = [
            f"{month:%Y-%m}" for month in future if month not in forecast_prices
        ]
        if missing_months:
            raise ValueError(
                f"Нет прогноза MATIF за месяцы: {', '.join(missing_months)}"
            )
        forecast_total = sum((forecast_prices[month] for month in future), Decimal(0))
    price = (actual_total + forecast_total) / len(months)
    return AnnualAverage(year, first.observed_month, price, len(actuals), len(future))


def write_baseline_csv(forecasts: list[MonthlyForecast], destination: Path) -> None:
    write_csv(
        destination,
        ["forecast_month", "price", "unit", "observed_month", "method"],
        (
            (
                f"{row.month:%Y-%m}",
                row.price,
                TARGET.unit,
                f"{row.observed_month:%Y-%m}",
                "naive",
            )
            for row in forecasts
        ),
    )


def write_csv(
    destination: Path, header: Iterable[str], rows: Iterable[Iterable]
) -> None:
    """Replace a CSV only after the new contents have been written completely."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=destination.parent, mode="w", encoding="utf-8", newline="", delete=False
        ) as output:
            temporary = Path(output.name)
            writer = csv.writer(output)
            writer.writerow(header)
            writer.writerows(rows)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    period = parser.add_mutually_exclusive_group()
    period.add_argument(
        "--through", metavar="YYYY-MM", help="last forecast month, inclusive"
    )
    period.add_argument(
        "--year", type=int, metavar="YYYY", help="calendar-year average"
    )
    parser.add_argument("--output", type=Path, help="forecast CSV destination")
    args = parser.parse_args()
    if args.year is not None:
        if args.output is not None:
            parser.error("--output доступен для помесячного прогноза")
        try:
            average = annual_average(args.year, args.db)
        except (sqlite3.Error, OSError, ValueError) as error:
            parser.error(str(error))
        price = average.price.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        print(f"Средняя цена MATIF за {average.year} год — {price} {TARGET.unit}")
        print(
            f"Фактических месяцев — {average.actual_months}, прогнозных — {average.forecast_months}"
        )
        if average.forecast_months:
            print(
                f"Основа прогноза — фактическая цена за {average.observed_month:%Y-%m}"
            )
        return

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
            f"Наивный прогноз MATIF на {forecast.month:%Y-%m} — {forecast.price:.2f} {TARGET.unit}"
        )
    else:
        print(
            f"Помесячный наивный прогноз MATIF с {forecast.month:%Y-%m} по {forecasts[-1].month:%Y-%m}"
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
