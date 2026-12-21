import csv
from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from wheat.db.schema import OBSERVATION_COLUMNS, upsert_observations
from wheat.models.forecast import (
    AnnualAverage,
    MonthlyForecast,
    annual_average,
    forecast_next_month,
    forecast_path,
    write_baseline_csv,
)


@pytest.fixture
def forecast_db(tmp_path):
    db_path = tmp_path / "wheat.sqlite3"
    data = pd.DataFrame(
        [
            ("matif_wheat", month, price, "USD/t", forecast, "file:///x", "2026-01-01")
            for month, price, forecast in [
                ("2025-10-01", 215, False),
                ("2025-12-01", 225, False),
                ("2026-01-01", 230, True),
            ]
        ],
        columns=OBSERVATION_COLUMNS,
    )
    upsert_observations(data, db_path)
    return db_path


def test_forecast_uses_latest_actual_and_advances_one_calendar_month(forecast_db):
    assert forecast_next_month(forecast_db) == MonthlyForecast(
        date(2026, 1, 1), date(2025, 12, 1), 225.0
    )


def test_forecast_path_exports_every_month_with_the_same_observed_price(
    forecast_db, tmp_path
):
    forecasts = forecast_path(date(2027, 1, 1), forecast_db)
    target = tmp_path / "processed" / "forecast.csv"
    write_baseline_csv(forecasts, target)
    output = target.read_bytes()
    write_baseline_csv(forecasts, target)
    assert target.read_bytes() == output
    rows = list(csv.DictReader(output.decode("utf-8").splitlines()))

    assert [row["forecast_month"] for row in rows] == [
        *(f"2026-{month:02}" for month in range(1, 13)),
        "2027-01",
    ]
    assert {row["observed_month"] for row in rows} == {"2025-12"}
    assert {float(row["price"]) for row in rows} == {225.0}
    assert {row["method"] for row in rows} == {"naive"}
    assert {row["unit"] for row in rows} == {"USD/t"}
    with pytest.raises(ValueError, match="не раньше 2026-01"):
        forecast_path(date(2025, 12, 1), forecast_db)


def test_annual_average_uses_actuals_then_baseline(forecast_db):
    data = pd.DataFrame(
        [
            ("matif_wheat", month, price, "USD/t", forecast, "file:///x", "2026-03-01")
            for month, price, forecast in [
                ("2026-01-01", 209.58, False),
                ("2026-02-01", 222, False),
                ("2026-03-01", 230, True),
            ]
        ],
        columns=OBSERVATION_COLUMNS,
    )
    upsert_observations(data, forecast_db)

    origin = date(2026, 2, 1)
    assert annual_average(2026, forecast_db) == AnnualAverage(
        2026, origin, Decimal("220.965"), 2, 10
    )
    assert annual_average(2028, forecast_db) == AnnualAverage(
        2028, origin, Decimal(222), 0, 12
    )


def test_annual_average_requires_all_past_months(forecast_db):
    with pytest.raises(ValueError, match="Нет фактических цен MATIF.*2025-11"):
        annual_average(2025, forecast_db)
