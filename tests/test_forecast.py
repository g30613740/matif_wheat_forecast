from datetime import date

import pandas as pd

from wheat.db.schema import OBSERVATION_COLUMNS, upsert_observations
from wheat.models.forecast import MonthlyForecast, forecast_next_month


def test_forecast_uses_latest_actual_and_advances_one_calendar_month(tmp_path):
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

    assert forecast_next_month(db_path) == MonthlyForecast(
        date(2026, 1, 1), date(2025, 12, 1), 225.0
    )
