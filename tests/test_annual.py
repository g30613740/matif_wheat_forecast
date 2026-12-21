import pandas as pd
import pytest

from wheat.models.annual import MODELS, annual_backtest


def test_annual_forecasts_use_only_prices_known_through_august():
    months = pd.date_range("2017-09", "2022-12", freq="MS")
    prices = pd.Series(range(96, 160), index=months, dtype=float)
    changed = prices.copy()
    changed.loc["2020-09":] += 60

    for lead, expected in (
        (0, (124 + 131) / 2 * 8 / 12 + 131 * 4 / 12),
        (2, 131),
    ):
        row = annual_backtest(prices, lead).loc[2020]
        updated = annual_backtest(changed, lead).loc[2020]

        assert row["target_year"] == 2020 + lead
        assert row["naive"] == pytest.approx(expected)
        assert updated["actual"] == row["actual"] + (20 if lead == 0 else 60)
        pd.testing.assert_series_equal(updated[list(MODELS)], row[list(MODELS)])


def test_annual_backtest_skips_incomplete_target_years():
    months = pd.date_range("2017-09", "2023-08", freq="MS")
    prices = pd.Series(200.0, index=months).drop(pd.Timestamp("2022-12"))

    rows = annual_backtest(prices, 0)

    assert rows.index.tolist() == [2020, 2021]
    assert rows["actual"].tolist() == [200.0, 200.0]
