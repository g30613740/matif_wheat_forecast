"""Compare one-month MATIF forecasts with expanding historical training windows."""

import argparse
import sqlite3
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH
from wheat.db.wasde import load_wheat_revisions
from wheat.models.baseline import error_metrics

EVALUATION_START = date(2015, 1, 1)
HOLDOUT_START = date(2022, 1, 1)
MIN_TRAIN_MONTHS = 60
MODELS = ("naive", "seasonal", "ar1", "ar3")
WASDE_MODELS = ("naive", "ar1", "ar1_wasde")


def walk_forward(
    prices: pd.Series,
    *,
    start: date = EVALUATION_START,
    revisions: pd.Series | None = None,
) -> pd.DataFrame:
    """Return actual and predicted prices on the same test months for all models."""
    prices = prices.asfreq("MS")
    change = prices.diff()
    samples = pd.DataFrame(
        {
            "actual": prices,
            "previous": prices.shift(),
            "change": change,
            "lag1": change.shift(),
        }
    )
    regression_features = {"ar1": ["lag1"]}
    if revisions is None:
        samples["lag2"] = change.shift(2)
        samples["lag3"] = change.shift(3)
        regression_features["ar3"] = ["lag1", "lag2", "lag3"]
        models = MODELS
    else:
        samples["revision"] = revisions
        regression_features["ar1_wasde"] = ["lag1", "revision"]
        models = WASDE_MODELS
    samples = samples.dropna()

    months = samples.index.month.to_numpy()
    changes = samples["change"].to_numpy()
    designs = {
        model: np.column_stack([np.ones(len(samples)), samples[features].to_numpy()])
        for model, features in regression_features.items()
    }
    first = max(MIN_TRAIN_MONTHS, samples.index.searchsorted(pd.Timestamp(start)))
    forecasts = []
    for index in range(first, len(samples)):
        historical_changes = changes[:index]
        previous = samples["previous"].iat[index]
        predictions = {"naive": previous}
        if revisions is None:
            seasonal_changes = historical_changes[months[:index] == months[index]]
            seasonal = seasonal_changes.mean() if seasonal_changes.size else 0.0
            predictions["seasonal"] = previous + seasonal
        for model, design in designs.items():
            weights = np.linalg.lstsq(design[:index], historical_changes, rcond=None)[0]
            predictions[model] = previous + design[index] @ weights
        forecasts.append(predictions)

    evaluated = samples.iloc[first:]
    result = pd.DataFrame(forecasts, index=evaluated.index, columns=models)
    result.insert(0, "actual", evaluated["actual"])
    return result


def comparison_metrics(forecasts: pd.DataFrame) -> pd.DataFrame:
    errors = forecasts.drop(columns="actual").subtract(forecasts["actual"], axis=0)
    return pd.DataFrame(
        [error_metrics(errors[model]) for model in errors],
        index=errors.columns,
        columns=["MAE", "RMSE"],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--start", type=date.fromisoformat, default=EVALUATION_START)
    parser.add_argument(
        "--holdout-start", type=date.fromisoformat, default=HOLDOUT_START
    )
    parser.add_argument(
        "--wasde",
        action="store_true",
        help="compare models with and without WASDE revisions",
    )
    args = parser.parse_args()
    if args.start >= args.holdout_start:
        parser.error("--start must precede --holdout-start")
    try:
        prices = load_matif_prices(args.db)
        revisions = load_wheat_revisions(args.db)["revision"] if args.wasde else None
        forecasts = walk_forward(prices, start=args.start, revisions=revisions)
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot evaluate MATIF observations from {args.db}: {error}")

    holdout_start = pd.Timestamp(args.holdout_start)
    selection = forecasts.loc[forecasts.index < holdout_start]
    holdout = forecasts.loc[forecasts.index >= holdout_start]
    if selection.empty or holdout.empty:
        parser.error(
            "Need historical forecasts in both the selection and holdout periods"
        )

    selection_scores = comparison_metrics(selection)
    holdout_scores = comparison_metrics(holdout)
    for label, sample, scores in (
        ("Model selection", selection, selection_scores),
        ("Holdout", holdout, holdout_scores),
    ):
        first = sample.index[0].date()
        last = sample.index[-1].date()
        print(f"{label}, {first} to {last}, {len(sample)} months ({TARGET.unit})")
        print(scores.to_string(float_format="%.2f"))

    selected = selection_scores["MAE"].idxmin()
    holdout_gain = (
        holdout_scores.at["naive", "MAE"] - holdout_scores.at[selected, "MAE"]
    )
    print(f"Selected on earlier months: {selected}")
    print(f"Holdout MAE reduction against naive: {holdout_gain:+.2f} {TARGET.unit}")


if __name__ == "__main__":
    main()
