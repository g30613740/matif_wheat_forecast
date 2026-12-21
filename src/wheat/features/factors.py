"""Build MATIF predictors available by the end of each observed month."""

from pathlib import Path

import pandas as pd

from wheat.config import COLLECT_SERIES, PINK_SHEET_URL, SUPPORT_SERIES
from wheat.db.prices import load_matif_prices, load_monthly_prices
from wheat.db.schema import DB_PATH
from wheat.db.wasde import load_latest_season_ratios

MATIF_FEATURES = ("change_1m", "change_3m", "change_12m", "distance_mean_36m")
SUPPORT_FACTORS = tuple(series.series_id for series in SUPPORT_SERIES[1:])
MARKET_FACTORS = tuple(
    series.series_id for series in COLLECT_SERIES if series.source == PINK_SHEET_URL
)
WASDE_FACTORS = ("wheat_stocks_to_use", "corn_stocks_to_use")
FEATURE_SETS = {
    "matif": MATIF_FEATURES,
    "support": MATIF_FEATURES + SUPPORT_FACTORS,
    "external": MATIF_FEATURES + SUPPORT_FACTORS + MARKET_FACTORS + WASDE_FACTORS,
}


def load_factor_history(db_path: Path = DB_PATH) -> pd.DataFrame:
    """Index features by origin month and keep unavailable values missing."""
    prices = load_matif_prices(db_path)
    features = pd.DataFrame({"price": prices})
    for lag in (1, 3, 12):
        features[f"change_{lag}m"] = prices.diff(lag)
    features["distance_mean_36m"] = prices - prices.rolling(36).mean()

    previous_months = features.index - pd.offsets.MonthBegin(1)
    for series_id in SUPPORT_FACTORS + MARKET_FACTORS:
        values = load_monthly_prices(series_id, db_path)
        features[series_id] = values.reindex(previous_months).to_numpy()

    releases = load_latest_season_ratios(db_path)
    cutoff_dates = features.index + pd.offsets.MonthEnd(0)
    for series_id in WASDE_FACTORS:
        reports = releases.loc[releases["series_id"] == series_id]
        ratios = reports.set_index(pd.to_datetime(reports["issued_on"]))["ratio"]
        features[series_id] = (
            ratios.reindex(cutoff_dates, method="ffill").astype(float).to_numpy()
        )
    return features
