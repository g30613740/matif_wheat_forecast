from datetime import date

import pandas as pd

from wheat.db.schema import OBSERVATION_COLUMNS, upsert_observations
from wheat.models.baseline import Prediction, previous_month_backtest


def test_backtest_uses_preceding_observed_month_without_crossing_gaps(tmp_path):
    db_path = tmp_path / "wheat.sqlite3"
    observations = pd.DataFrame(
        [
            (
                series,
                month,
                price,
                "USD/t",
                forecast,
                "file:///source.xlsx",
                "2025-07-01",
            )
            for series, month, price, forecast in [
                ("matif_wheat", "2024-12-01", 200, False),
                ("matif_wheat", "2025-01-01", 210, False),
                ("matif_wheat", "2025-01-01", 999, True),
                ("matif_wheat", "2025-02-01", 205, False),
                ("matif_wheat", "2025-03-01", 999, True),
                ("brent", "2025-03-01", 70, False),
                ("matif_wheat", "2025-04-01", 220, False),
                ("matif_wheat", "2025-05-01", 215, False),
            ]
        ],
        columns=OBSERVATION_COLUMNS,
    )
    upsert_observations(observations, db_path)

    assert previous_month_backtest(db_path) == [
        Prediction("2025-01-01", 210, 200),
        Prediction("2025-02-01", 205, 210),
        Prediction("2025-05-01", 215, 220),
    ]
    assert previous_month_backtest(db_path, start=date(2025, 2, 1)) == [
        Prediction("2025-02-01", 205, 210),
        Prediction("2025-05-01", 215, 220),
    ]
