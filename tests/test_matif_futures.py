from datetime import datetime

import pandas as pd

from wheat.collectors.matif_futures import read_settlements
from wheat.models.futures_comparison import monthly_curves


def test_paris_workbook_keeps_expiries_and_ignores_nearby(tmp_path):
    path = tmp_path / "settlements.xlsx"
    pd.DataFrame(
        [
            [
                None,
                "Futures prices daily report for Paris Wheat",
                None,
                None,
                None,
                None,
            ],
            [None, "Date", "Export currency", "Nearby", "Sep 2026", "Sep 2027"],
            [None, datetime(2026, 8, 24), "EUR", 201, 202, 212],
            [None, datetime(2026, 8, 25), "EUR", 203, 204, None],
        ]
    ).to_excel(path, header=False, index=False)
    rows = read_settlements(path)
    assert rows["value"].tolist() == [202, 204, 212]
    assert rows["delivery"].map(lambda delivery: delivery.year).tolist() == [
        2026,
        2026,
        2027,
    ]


def test_curve_uses_one_available_day_and_previous_months_exchange_rate():
    quotes = pd.DataFrame(
        {
            "date": pd.to_datetime(["2026-08-24"] * 4 + ["2026-08-26"]),
            "delivery": pd.to_datetime(
                ["2026-08-01", "2026-09-01", "2027-09-01", "2027-12-01", "2027-12-01"]
            ),
            "value": [198, 200, 214, 220, 280],
        }
    )
    months = pd.date_range("2026-07-01", periods=2, freq="MS")
    curves = monthly_curves(quotes, pd.Series([1.2, 1.4], index=months), months)
    august = curves.iloc[1]
    assert august["spread_eur"] == 14
    assert august[16] == 264
    assert pd.isna(august[52])
