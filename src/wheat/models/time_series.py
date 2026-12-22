"""Fit simple MATIF price paths using data known at each origin."""

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import Holt

from wheat.models.fx import AVERAGE_MONTHS

PATH_METHODS = ("usd36", "eur36", "mean_reversion", "arima_110", "holt_damped")


def currency_averages(prices: pd.Series, rates: pd.Series) -> pd.DataFrame:
    """Use prices and same-month exchange rates through the previous month."""
    rates = rates.reindex(prices.index).where(lambda values: values.gt(0))
    return pd.DataFrame(
        {
            "usd36": prices.rolling(AVERAGE_MONTHS).mean().shift(1),
            "eur36": (prices / rates).rolling(AVERAGE_MONTHS).mean().shift(1)
            * rates.shift(1),
        }
    )


def mean_reversion_path(prices: pd.Series, horizons: np.ndarray) -> np.ndarray:
    """Estimate monthly persistence of the price gap relative to its trailing mean."""
    previous_gap = prices.shift(1) - prices.rolling(AVERAGE_MONTHS).mean().shift(1)
    sample = pd.concat([previous_gap, prices.diff()], axis=1).dropna().to_numpy()
    gaps, changes = sample.T
    squared_gaps = gaps @ gaps
    persistence = (
        np.clip(1 + (gaps @ changes) / squared_gaps, 0, 1) if squared_gaps else 1
    )
    anchor = prices.iloc[-AVERAGE_MONTHS:].mean()
    return anchor + (prices.iat[-1] - anchor) * persistence**horizons


def fit_paths(
    prices: pd.Series, averages: pd.Series, horizons: np.ndarray
) -> pd.DataFrame:
    """Forecast each requested horizon from one known prefix of the price series."""
    max_horizon = int(horizons.max())
    changes = np.diff(prices.to_numpy())
    lagged = changes[:-1]
    squared_changes = lagged @ lagged
    ar = (
        np.clip(lagged @ changes[1:] / squared_changes, -1, 1) if squared_changes else 0
    )
    arima = prices.iat[-1] + changes[-1] * np.cumsum(
        ar ** np.arange(1, max_horizon + 1)
    )
    holt = Holt(prices, damped_trend=True, initialization_method="estimated").fit()
    return pd.DataFrame(
        {
            "usd36": averages["usd36"],
            "eur36": averages["eur36"],
            "mean_reversion": mean_reversion_path(prices, horizons),
            "arima_110": arima[horizons - 1],
            "holt_damped": np.asarray(holt.forecast(max_horizon))[horizons - 1],
        },
        index=pd.Index(horizons, name="horizon"),
    )
