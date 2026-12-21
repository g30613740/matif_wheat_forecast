from datetime import date

import pandas as pd
import pytest

from wheat.models.fx import MODELS, currency_backtest


def test_currency_forecasts_use_observed_rates_before_the_target():
    months = pd.date_range("2000-01", "2003-01", freq="MS")
    prices = pd.Series([100.0] * 35 + [240.0, 260.0], index=months)
    rates = pd.Series([1.0] * 35 + [1.2, 1.4], index=months)
    origin, target = months[-2:]

    forecasts = currency_backtest(prices, rates, 1, start=date(2000, 1, 1))
    euro_average = (35 * 100 + 240 / 1.2) / 36
    fx_average = (35 + 1.2) / 36

    assert forecasts.index.tolist() == [origin]
    assert forecasts.at[origin, "target_month"] == target
    assert forecasts.at[origin, "actual"] == 260
    assert forecasts.loc[origin, list(MODELS)].tolist() == pytest.approx(
        [
            240,
            (35 * 100 + 240) / 36,
            euro_average * 1.2,
            200 * fx_average,
            euro_average * fx_average,
        ]
    )

    prices.at[target] = 280
    rates.at[target] = 1.6
    updated = currency_backtest(prices, rates, 1, start=date(2000, 1, 1))
    assert updated.at[origin, "actual"] == 280
    pd.testing.assert_frame_equal(updated[list(MODELS)], forecasts[list(MODELS)])


def test_missing_rate_removes_the_origin_from_all_models():
    months = pd.date_range("2000-01", "2003-02", freq="MS")
    prices = pd.Series(200.0, index=months)
    rates = pd.Series(1.2, index=months).drop(months[-3])

    assert currency_backtest(prices, rates, 1, start=date(2000, 1, 1)).empty
