from unittest.mock import Mock

import pandas as pd
import pytest
from langchain_core.language_models import BaseChatModel
from langchain_core.runnables import RunnableLambda

from wheat.agent.graph import ModelIntent, build_agent
from wheat.agent.questions import grounded_request
from wheat.db.schema import OBSERVATION_COLUMNS, upsert_observations
from wheat.models.factor_path import FORECAST_COLUMNS
from wheat.models.forecast import write_csv


@pytest.mark.parametrize(
    ("question", "prediction", "expected"),
    [
        (
            "Дай прогноз до конца 2027 года в базовом сценарии",
            "annual",
            {"intent": "monthly", "month": "2027-12"},
        ),
        (
            "Какая цена MATIF в декабре 2027 года?",
            "unsupported",
            {"intent": "monthly", "month": "2027-12", "single_month": True},
        ),
        (
            "Сколько в среднем стоила пшеница в 2025 году?",
            "monthly",
            {"intent": "annual", "year": 2025},
        ),
        (
            "Что будет, если Brent подешевеет на 12,5 процента?",
            "monthly",
            {"intent": "brent", "shock_percent": -12.5},
        ),
        (
            "Как изменится цена пшеницы, если Brent снизится на 20%?",
            "brent",
            {"intent": "brent", "shock_percent": -20},
        ),
        (
            "Что будет, если кукуруза подорожает на 20%?",
            "brent",
            {"intent": "unsupported"},
        ),
    ],
)
def test_request_parameters_are_grounded_in_the_question(
    question, prediction, expected
):
    request = grounded_request(question, prediction)
    assert request.model_dump(exclude_none=True, exclude_defaults=True) == expected


def test_agent_uses_annual_average_and_respects_the_forecast_boundary(tmp_path):
    db_path = tmp_path / "wheat.sqlite3"
    readings = pd.DataFrame(
        [("matif_wheat", "2026-08-01", 250, "USD/t", False, "file:///x", "2026-09-01")],
        columns=OBSERVATION_COLUMNS,
    )
    upsert_observations(readings, db_path)
    model = Mock(spec=BaseChatModel)
    model.with_structured_output.return_value = RunnableLambda(
        lambda messages: ModelIntent(intent="annual")
    )
    agent = build_agent(model, db_path)

    result = agent.invoke({"question": "Какая средняя цена MATIF в 2028 году?"})
    assert "250,00 USD/т" in result["answer"]
    assert "наивным прогнозом — 12" in result["answer"]
    result = agent.invoke({"question": "Какая средняя цена MATIF в 2032 году?"})
    assert "заканчивается в 2030-12" in result["answer"]
    assert "USD/т" not in result["answer"]


def test_agent_takes_exact_month_and_annual_average_from_the_same_file(tmp_path):
    db_path = tmp_path / "wheat.sqlite3"
    upsert_observations(
        pd.DataFrame(
            [
                (
                    "matif_wheat",
                    "2026-08-01",
                    250,
                    "USD/t",
                    False,
                    "file:///x",
                    "2026-09-01",
                )
            ],
            columns=OBSERVATION_COLUMNS,
        ),
        db_path,
    )
    forecast_csv = tmp_path / "forecast.csv"
    months = pd.date_range("2026-09-01", "2028-12-01", freq="MS")
    write_csv(
        forecast_csv,
        FORECAST_COLUMNS,
        (
            (
                f"{month:%Y-%m}",
                310 if month.year < 2028 else 300 + month.month,
                "USD/t",
                "2026-08",
                "lightgbm_external",
                250,
            )
            for month in months
        ),
    )
    model = Mock(spec=BaseChatModel)
    model.with_structured_output.return_value = RunnableLambda(
        lambda messages: ModelIntent(intent="monthly")
    )
    agent = build_agent(model, db_path, forecast_csv)
    december = agent.invoke({"question": "Какая цена MATIF в декабре 2027 года?"})
    assert "2027-12 — 310,00 USD/т" in december["answer"]
    annual = agent.invoke({"question": "Какая средняя цена MATIF в 2028 году?"})
    assert "306,50 USD/т" in annual["answer"]
    naive_month = agent.invoke({"question": "Каков наивный прогноз на декабрь 2027 года?"})
    assert "Наивный прогноз MATIF на 2027-12 — 250,00 USD/т" in naive_month["answer"]
    naive_annual = agent.invoke(
        {"question": "Какая средняя цена MATIF в 2028 году по наивному прогнозу?"}
    )
    assert "250,00 USD/т" in naive_annual["answer"]
