"""Translate validated requests into reproducible MATIF answers."""

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from wheat.models.brent import brent_scenario
from wheat.models.factor_path import FORECAST_END, read_forecast
from wheat.models.forecast import (
    MonthlyForecast,
    annual_average,
    forecast_next_month,
    forecast_path,
)

SUPPORTED = (
    "Я могу показать прогноз MATIF до декабря 2030 года, среднюю "
    "цену за указанный год или сценарий изменения Brent. Для сценария укажите "
    "процент роста или снижения Brent."
)


Intent = Literal["monthly", "annual", "brent", "unsupported"]


class ForecastRequest(BaseModel):
    intent: Intent
    year: int | None = None
    month: str | None = None
    single_month: bool = False
    naive: bool = False
    shock_percent: float | None = None


def _monthly(request: ForecastRequest, db_path: Path, forecast_csv: Path | None) -> str:
    if request.month is not None:
        if re.fullmatch(r"\d{4}-\d{2}", request.month) is None:
            raise ValueError("Укажите месяц в формате ГГГГ-ММ.")
        try:
            end = date.fromisoformat(f"{request.month}-01")
        except ValueError as error:
            raise ValueError("Укажите существующий месяц в формате ГГГГ-ММ.") from error
    else:
        end = forecast_next_month(db_path).month
    if end > FORECAST_END:
        raise ValueError(f"Горизонт прогноза заканчивается в {FORECAST_END:%Y-%m}.")
    if request.naive or forecast_csv is None:
        path = forecast_path(end, db_path)
        first = path[0]
        return _naive_monthly(
            first, end, len(path), request.single_month or len(path) == 1
        )

    first = forecast_next_month(db_path)
    if end < first.month:
        raise ValueError(f"Прогноз начинается с {first.month:%Y-%m}.")
    path = [row for row in read_forecast(forecast_csv, first) if row.month <= end]
    if path[-1].month != end:
        raise ValueError(f"В файле нет прогноза MATIF за {end:%Y-%m}.")
    if request.single_month:
        path = path[-1:]
    if all(row.method == "naive" for row in path):
        return _naive_monthly(
            first, end, len(path), len(path) == 1, f"{path[0].price:.2f}"
        )
    if len(path) == 1:
        row = path[0]
        price = f"{row.price:.2f}".replace(".", ",")
        return f"Прогноз MATIF на {end:%Y-%m} — {price} USD/т. Метод — {row.method}."
    prices = "\n".join(
        f"{row.month:%Y-%m} — {row.price:.2f}".replace(".", ",") for row in path
    )
    return f"Помесячный прогноз MATIF в USD/т\n{prices}"


def _naive_monthly(
    first: MonthlyForecast,
    end: date,
    count: int,
    single: bool,
    price: str | None = None,
) -> str:
    price = (price or f"{first.price:.2f}").replace(".", ",")
    if single:
        period = f"на {end:%Y-%m} — {price} USD/т."
    else:
        period = (
            f"с {first.month:%Y-%m} по {end:%Y-%m} — {price} USD/т "
            f"в каждом из {count} прогнозных месяцев."
        )
    return (
        f"Наивный прогноз MATIF {period} "
        f"Используем последнюю известную цену за {first.observed_month:%Y-%m}."
    )


def _annual(request: ForecastRequest, db_path: Path, forecast_csv: Path | None) -> str:
    if request.year is None:
        raise ValueError("Укажите год для расчёта средней цены.")
    if request.year > FORECAST_END.year:
        raise ValueError(f"Горизонт прогноза заканчивается в {FORECAST_END:%Y-%m}.")
    if request.year < 1:
        raise ValueError("Укажите корректный календарный год.")
    published = None
    if not request.naive and forecast_csv is not None:
        first = forecast_next_month(db_path)
        if request.year >= first.month.year:
            published = [
                row
                for row in read_forecast(forecast_csv, first)
                if row.month.year == request.year
            ]
    forecast_prices = (
        None if published is None else {row.month: row.price for row in published}
    )
    result = annual_average(request.year, db_path, forecast_prices=forecast_prices)
    price = f"{result.price:.2f}".replace(".", ",")
    answer = (
        f"Средняя цена MATIF за {result.year} год — {price} USD/т. "
        f"Фактических месяцев — {result.actual_months} из 12."
    )
    if published and any(row.method != "naive" for row in published):
        answer += f" Месяцев из файла прогноза — {result.forecast_months}."
    elif result.forecast_months:
        answer += (
            f" Месяцев с наивным прогнозом — {result.forecast_months}, "
            f"для них взята цена за {result.observed_month:%Y-%m}."
        )
    return answer


def _brent(request: ForecastRequest, db_path: Path) -> str:
    if request.shock_percent is None:
        raise ValueError("Укажите, на сколько процентов меняется цена Brent.")
    scenario = brent_scenario(request.shock_percent, db_path)
    shock = f"{scenario.shock_percent:+g}".replace(".", ",")
    difference = f"{scenario.price_difference:+.2f}".replace(".", ",")
    reference = f"{scenario.reference_price:.2f}".replace(".", ",")
    answer = (
        f"При изменении Brent на {shock}% разница в цене MATIF по модели в том же месяце "
        f"составляет {difference} USD/т по сравнению со сценарием с неизменным Brent. "
        f"Исходная цена MATIF — {reference} USD/т за {scenario.observed_month:%Y-%m}. "
        "Это условная оценка исторической связи. Причинный эффект неизвестен."
    )
    if scenario.extrapolation:
        answer += (
            " Такой скачок выходит за пределы наблюдавшихся месячных изменений Brent."
        )
    return answer


def answer_request(
    request: ForecastRequest, db_path: Path, forecast_csv: Path | None = None
) -> str:
    if request.intent == "monthly":
        return _monthly(request, db_path, forecast_csv)
    if request.intent == "annual":
        return _annual(request, db_path, forecast_csv)
    if request.intent == "brent":
        return _brent(request, db_path)
    return SUPPORTED
