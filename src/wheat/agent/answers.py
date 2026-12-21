"""Translate validated requests into reproducible MATIF answers."""

import re
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from wheat.models.brent import brent_scenario
from wheat.models.forecast import annual_average, forecast_next_month, forecast_path

FORECAST_END = date(2030, 12, 1)
SUPPORTED = (
    "Я могу рассчитать наивный прогноз MATIF до декабря 2030 года, среднюю "
    "цену за указанный год или сценарий изменения Brent. Для сценария укажите "
    "процент роста или снижения Brent."
)


Intent = Literal["monthly", "annual", "brent", "unsupported"]


class ForecastRequest(BaseModel):
    intent: Intent
    year: int | None = None
    month: str | None = None
    single_month: bool = False
    shock_percent: float | None = None


def _monthly(request: ForecastRequest, db_path: Path) -> str:
    if request.month is None:
        first = forecast_next_month(db_path)
        if first.month > FORECAST_END:
            raise ValueError(
                f"Горизонт наивного прогноза заканчивается в {FORECAST_END:%Y-%m}."
            )
        price = f"{first.price:.2f}".replace(".", ",")
        return (
            f"Наивный прогноз MATIF на {first.month:%Y-%m} — {price} USD/т. "
            f"Используем последнюю известную цену за {first.observed_month:%Y-%m}."
        )
    if re.fullmatch(r"\d{4}-\d{2}", request.month) is None:
        raise ValueError("Укажите месяц в формате ГГГГ-ММ.")
    try:
        end = date.fromisoformat(f"{request.month}-01")
    except ValueError as error:
        raise ValueError("Укажите существующий месяц в формате ГГГГ-ММ.") from error
    if end > FORECAST_END:
        raise ValueError(
            f"Горизонт наивного прогноза заканчивается в {FORECAST_END:%Y-%m}."
        )
    path = forecast_path(end, db_path)
    first = path[0]
    price = f"{first.price:.2f}".replace(".", ",")
    if request.single_month or len(path) == 1:
        forecast = f"на {end:%Y-%m} — {price} USD/т."
    else:
        forecast = (
            f"с {first.month:%Y-%m} по {end:%Y-%m} — {price} USD/т "
            f"в каждом из {len(path)} прогнозных месяцев."
        )
    return (
        f"Наивный прогноз MATIF {forecast} "
        f"Используем последнюю известную цену за {first.observed_month:%Y-%m}."
    )


def _annual(request: ForecastRequest, db_path: Path) -> str:
    if request.year is None:
        raise ValueError("Укажите год для расчёта средней цены.")
    if request.year > FORECAST_END.year:
        raise ValueError(
            f"Горизонт наивного прогноза заканчивается в {FORECAST_END:%Y-%m}."
        )
    if request.year < 1:
        raise ValueError("Укажите корректный календарный год.")
    result = annual_average(request.year, db_path)
    price = f"{result.price:.2f}".replace(".", ",")
    answer = (
        f"Средняя цена MATIF за {result.year} год — {price} USD/т. "
        f"Фактических месяцев — {result.actual_months} из 12."
    )
    if result.forecast_months:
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


def answer_request(request: ForecastRequest, db_path: Path) -> str:
    if request.intent == "monthly":
        return _monthly(request, db_path)
    if request.intent == "annual":
        return _annual(request, db_path)
    if request.intent == "brent":
        return _brent(request, db_path)
    return SUPPORTED
