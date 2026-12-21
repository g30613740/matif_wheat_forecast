from datetime import date

import numpy as np
import pandas as pd

from wheat.models.horizons import MODELS, horizon_backtest, split_evaluation


def test_horizon_training_cannot_see_prices_beyond_its_origin():
    dates = pd.date_range("2000-01-01", "2019-12-01", freq="MS")
    time = np.arange(len(dates))
    prices = pd.Series(150 + time + 20 * np.sin(time / 4), index=dates)
    stocks = pd.Series(30 + np.cos(time / 8), index=dates)
    origin = pd.Timestamp("2014-12-01")

    first = horizon_backtest(prices, stocks, 16)
    changed = prices.copy()
    changed.loc["2015-01":] += 50
    updated = horizon_backtest(changed, stocks, 16)

    assert first.loc[origin, "target_month"] == pd.Timestamp("2016-04-01")
    assert updated.loc[origin, "actual"] == first.loc[origin, "actual"] + 50
    pd.testing.assert_series_equal(
        first.loc[origin, list(MODELS)], updated.loc[origin, list(MODELS)]
    )


def test_horizon_selection_excludes_targets_unknown_at_holdout_start():
    origins = pd.date_range("2020-07-01", "2022-01-01", freq="MS")
    forecasts = pd.DataFrame(
        {"target_month": origins + pd.offsets.MonthBegin(12)}, index=origins
    )

    selection, holdout = split_evaluation(forecasts, date(2022, 1, 1))

    assert selection.index[-1] == pd.Timestamp("2020-12-01")
    assert selection["target_month"].iloc[-1] == pd.Timestamp("2021-12-01")
    assert holdout.index[0] == pd.Timestamp("2021-12-01")
    assert holdout["target_month"].iloc[0] == pd.Timestamp("2022-12-01")
