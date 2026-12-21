import numpy as np
import pandas as pd
import pytest

from wheat.models.brent import MODELS, brent_backtest, brent_samples


def test_brent_lag_tracks_calendar_months_across_gaps():
    dates = pd.date_range("2020-01", "2020-06", freq="MS")
    prices = pd.Series(200.0, index=dates)
    brent = pd.Series([50.0, 60.0, 50.0, 60.0, 65.0, 65.0], index=dates)
    brent = brent.drop(pd.Timestamp("2020-02-01"))

    samples = brent_samples(prices, brent, lag_months=2)

    assert samples.index.tolist() == [pd.Timestamp("2020-06-01")]
    assert samples["brent_change"].iat[0] == pytest.approx(0.20)


def test_lagged_forecasts_are_invariant_to_changes_after_the_cutoff():
    dates = pd.date_range("2000-01", "2016-12", freq="MS")
    time = np.arange(len(dates))
    prices = pd.Series(150 + time + 20 * np.sin(time / 4), index=dates)
    brent = pd.Series(60 + 10 * np.cos(time / 5), index=dates)
    month = pd.Timestamp("2015-07-01")

    original = brent_backtest(brent_samples(prices, brent, lag_months=2))
    prices.loc["2015-07":] *= 1.2
    brent.loc["2015-06":] *= 1.5
    updated = brent_backtest(brent_samples(prices, brent, lag_months=2))

    assert updated.at[month, "actual"] == pytest.approx(
        original.at[month, "actual"] * 1.2
    )
    pd.testing.assert_series_equal(
        updated.loc[month, list(MODELS)], original.loc[month, list(MODELS)]
    )
