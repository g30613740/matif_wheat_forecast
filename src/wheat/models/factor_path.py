"""Publish the selected MATIF forecast and read it back for the agent."""

import argparse
import csv
import sqlite3
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import NamedTuple

import pandas as pd

from wheat.config import TARGET
from wheat.db.schema import DB_PATH
from wheat.models.forecast import MonthlyForecast, next_month_from_prices, write_csv

FORECAST_END = date(2030, 12, 1)
FORECAST_CSV = Path("data/processed/matif_forecast.csv")
FORECAST_COLUMNS = (
    "forecast_month",
    "price",
    "unit",
    "observed_month",
    "method",
    "naive_price",
)


class PublishedMonth(NamedTuple):
    month: date
    price: Decimal
    method: str


def read_forecast(path: Path, first: MonthlyForecast) -> list[PublishedMonth]:
    """Read a contiguous path and reject a release based on a different MATIF price."""
    expected_month = pd.Period(first.month, freq="M")
    result = []
    try:
        with path.open(encoding="utf-8", newline="") as source:
            rows = csv.DictReader(source)
            if not set(FORECAST_COLUMNS).issubset(rows.fieldnames or []):
                raise ValueError(f"В файле прогноза отсутствуют нужные столбцы: {path}")
            for row in rows:
                if row["observed_month"] != f"{first.observed_month:%Y-%m}" or Decimal(
                    row["naive_price"]
                ) != Decimal(str(first.price)):
                    raise ValueError(
                        f"Файл прогноза {path} нужно обновить для текущей базы MATIF."
                    )
                if row["forecast_month"] != str(expected_month):
                    raise ValueError(
                        f"В файле прогноза {path} ожидался месяц {expected_month}."
                    )
                price = Decimal(row["price"])
                if (
                    not price.is_finite()
                    or not row["method"]
                    or row["unit"] != TARGET.unit
                ):
                    raise ValueError(
                        f"Некорректная строка за {expected_month} в {path}."
                    )
                if row["method"] == "naive" and price != Decimal(row["naive_price"]):
                    raise ValueError(
                        f"Цена наивного прогноза за {expected_month} расходится с базовой в {path}."
                    )
                result.append(
                    PublishedMonth(
                        expected_month.start_time.date(), price, row["method"]
                    )
                )
                expected_month += 1
    except FileNotFoundError as error:
        raise ValueError(
            f"Файл прогноза {path} не найден. Выполните make forecast-path."
        ) from error
    except (csv.Error, InvalidOperation, TypeError) as error:
        raise ValueError(f"Не удалось прочитать данные прогноза из {path}.") from error
    if not result:
        raise ValueError(f"В файле прогноза {path} нет месячных цен.")
    return result


def publish_forecast(through: date, db_path: Path, destination: Path) -> None:
    from wheat.features.factors import load_factor_history
    from wheat.models.factors import (
        HORIZONS,
        FactorModels,
        absolute_errors,
        select_method,
    )

    if destination.resolve() == db_path.resolve():
        raise ValueError("Укажите для CSV путь, отличный от пути базы данных")
    history = load_factor_history(db_path)
    first = next_month_from_prices(history["price"])
    if through < first.month or through.day != 1:
        raise ValueError(f"Укажите конечный месяц не раньше {first.month:%Y-%m}")
    months = pd.date_range(first.month, through, freq="MS")
    if len(months) > max(HORIZONS):
        raise ValueError(f"Доступен прогноз максимум на {max(HORIZONS)} месяцев")
    models = FactorModels(history)
    rows = []
    for horizon, month in enumerate(months, start=1):
        selected = select_method(absolute_errors(models.backtest(horizon)))
        method, price = models.forecast(horizon, selected)
        rows.append(
            (
                f"{month:%Y-%m}",
                price,
                TARGET.unit,
                f"{first.observed_month:%Y-%m}",
                method,
                first.price,
            )
        )
    write_csv(destination, FORECAST_COLUMNS, rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--through", metavar="YYYY-MM", default=f"{FORECAST_END:%Y-%m}")
    parser.add_argument("--output", type=Path, default=FORECAST_CSV)
    args = parser.parse_args()
    try:
        through = date.fromisoformat(f"{args.through}-01")
        publish_forecast(through, args.db, args.output)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Помесячный прогноз MATIF по {through:%Y-%m} — {args.output}")


if __name__ == "__main__":
    main()
