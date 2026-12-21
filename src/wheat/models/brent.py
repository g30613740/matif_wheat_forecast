"""Evaluate Brent as a lagged predictor and as a conditional scenario input."""

import argparse
import sqlite3
from datetime import date
from pathlib import Path
from typing import NamedTuple

import numpy as np
import pandas as pd

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices, load_monthly_prices
from wheat.db.schema import DB_PATH
from wheat.models.train import (
    EVALUATION_START,
    HOLDOUT_START,
    MIN_TRAIN_MONTHS,
    comparison_metrics,
)

BRENT_LAG_MONTHS = 2
EXAMPLE_SHOCK = 0.20
MODELS = ("naive", "matif", "matif_brent")


class BrentScenario(NamedTuple):
    shock_percent: float
    observed_month: date
    reference_price: float
    change_points: float
    price_difference: float
    history_months: int
    extrapolation: bool


def brent_samples(
    prices: pd.Series, brent: pd.Series, *, lag_months: int
) -> pd.DataFrame:
    if lag_months < 0:
        raise ValueError("Brent lag must be nonnegative")
    prices = prices.asfreq("MS")
    brent = brent.asfreq("MS")
    matif_change = prices.pct_change(fill_method=None)
    return (
        pd.DataFrame(
            {
                "actual": prices,
                "previous": prices.shift(),
                "matif_change": matif_change,
                "matif_lag": matif_change.shift(),
                "brent_change": brent.pct_change(fill_method=None).shift(lag_months),
            },
            index=prices.index,
        )
        .replace([np.inf, -np.inf], np.nan)
        .dropna()
    )


def _design(samples: pd.DataFrame) -> np.ndarray:
    return np.column_stack(
        [np.ones(len(samples)), samples[["matif_lag", "brent_change"]].to_numpy()]
    )


def _brent_coefficient(samples: pd.DataFrame) -> float:
    weights = np.linalg.lstsq(_design(samples), samples["matif_change"], rcond=None)[0]
    return float(weights[-1])


def brent_scenario(shock_percent: float, db_path: Path = DB_PATH) -> BrentScenario:
    """Compare a same-month Brent shock with a flat Brent price."""
    if not np.isfinite(shock_percent) or shock_percent <= -100:
        raise ValueError("Изменение Brent должно быть конечным и больше −100%.")
    prices = load_matif_prices(db_path).dropna()
    brent = load_monthly_prices("brent", db_path)
    samples = brent_samples(prices, brent, lag_months=0)
    if len(samples) < MIN_TRAIN_MONTHS:
        raise ValueError("В базе недостаточно общей истории Brent и MATIF для расчёта.")
    shock = shock_percent / 100
    spread = _brent_coefficient(samples) * shock
    changes = samples["brent_change"]
    reference = float(prices.iat[-1])
    return BrentScenario(
        shock_percent,
        prices.index[-1].date(),
        reference,
        spread * 100,
        spread * reference,
        len(samples),
        not changes.min() <= shock <= changes.max(),
    )


def brent_backtest(
    samples: pd.DataFrame, *, start: date = EVALUATION_START
) -> pd.DataFrame:
    """Fit with earlier observations and compare errors on common months."""
    design = _design(samples)
    returns = samples["matif_change"].to_numpy()
    first = max(MIN_TRAIN_MONTHS, samples.index.searchsorted(pd.Timestamp(start)))
    predictions = []
    for index in range(first, len(samples)):
        previous = samples["previous"].iat[index]
        fitted_prices = []
        for width in (2, 3):
            weights = np.linalg.lstsq(
                design[:index, :width], returns[:index], rcond=None
            )[0]
            fitted_prices.append(previous * (1 + design[index, :width] @ weights))
        predictions.append((previous, *fitted_prices))

    result = pd.DataFrame(predictions, index=samples.index[first:], columns=MODELS)
    result.insert(0, "actual", samples["actual"])
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    try:
        prices = load_matif_prices(args.db)
        brent = load_monthly_prices("brent", args.db)
        lagged = brent_samples(prices, brent, lag_months=BRENT_LAG_MONTHS)
        conditional = brent_samples(prices, brent, lag_months=0)
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot evaluate Brent and MATIF from {args.db}: {error}")

    boundary = pd.Timestamp(HOLDOUT_START)
    for label, samples in (
        ("Forecast using Brent from two calendar months earlier", lagged),
        (
            "Conditional check given the realized Brent change in the target month",
            conditional,
        ),
    ):
        print(label)
        forecasts = brent_backtest(samples)
        for period, group in (
            ("Earlier", forecasts.loc[forecasts.index < boundary]),
            ("Later", forecasts.loc[forecasts.index >= boundary]),
        ):
            if group.empty:
                parser.error(f"No evaluable months in the {period.lower()} period")
            print(
                f"{period}, {group.index[0]:%Y-%m} to {group.index[-1]:%Y-%m}, {len(group)} months, {TARGET.unit}"
            )
            print(comparison_metrics(group).to_string(float_format="%.2f"))

    print(
        "Same-month sensitivity: +20% Brent versus flat Brent, same prior MATIF prices"
    )
    reference_price = prices.dropna().iloc[-1]
    for label, group in (
        ("Through 2021", conditional.loc[conditional.index < boundary]),
        ("Since 2022", conditional.loc[conditional.index >= boundary]),
        ("Full history", conditional),
    ):
        spread = _brent_coefficient(group) * EXAMPLE_SHOCK
        large_rises = group["brent_change"].ge(EXAMPLE_SHOCK).sum()
        print(
            f"{label}, {len(group)} months, {large_rises} Brent rises of at least 20%: "
            f"{spread * 100:+.2f} percentage points, {spread * reference_price:+.2f} "
            f"{TARGET.unit} at {reference_price:.2f} {TARGET.unit}"
        )


if __name__ == "__main__":
    main()
