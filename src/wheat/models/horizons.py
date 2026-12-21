"""Compare direct MATIF forecasts at fixed horizons with a flat price baseline."""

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
from wheat.models.train import (
    EVALUATION_START,
    HOLDOUT_START,
    MIN_TRAIN_MONTHS,
    comparison_metrics,
)

DEFAULT_HORIZONS = (1, 3, 6, 12, 16, 24, 36, 52)
MODELS = ("naive", "mean36", "matif", "matif_wasde")


def horizon_backtest(
    prices: pd.Series,
    stocks_to_use: pd.Series,
    months: int,
    *,
    start: date = EVALUATION_START,
) -> pd.DataFrame:
    """Use only training targets already observed at each forecast origin."""
    if months < 1:
        raise ValueError("Forecast horizons must be positive calendar months")

    prices = prices.asfreq("MS")
    average = prices.rolling(36).mean()
    samples = pd.DataFrame(
        {
            "target_month": prices.index + pd.offsets.MonthBegin(months),
            "actual": prices.shift(-months),
            "naive": prices,
            "mean36": average,
            "gap": average - prices,
            "momentum": prices.diff(3),
            "stocks": stocks_to_use,
        },
        index=prices.index,
    ).dropna()

    changes = (samples["actual"] - samples["naive"]).to_numpy()
    design = np.column_stack(
        [np.ones(len(samples)), samples[["gap", "momentum", "stocks"]].to_numpy()]
    )
    first_origin = pd.Timestamp(start) - pd.offsets.MonthBegin()
    start_index = samples.index.searchsorted(first_origin)
    records = []
    for index in range(start_index, len(samples)):
        origin = samples.index[index]
        known = samples["target_month"].searchsorted(origin, side="right")
        if known < MIN_TRAIN_MONTHS:
            continue
        sample = samples.iloc[index]
        row = {
            "origin": origin,
            **sample[["target_month", "actual", "naive", "mean36"]],
        }
        for model, width in (("matif", 3), ("matif_wasde", 4)):
            weights = np.linalg.lstsq(
                design[:known, :width], changes[:known], rcond=None
            )[0]
            row[model] = sample["naive"] + design[index, :width] @ weights
        records.append(row)

    forecasts = pd.DataFrame(
        records, columns=["origin", "target_month", "actual", *MODELS]
    )
    return forecasts.set_index(pd.DatetimeIndex(forecasts.pop("origin")))


def split_evaluation(
    forecasts: pd.DataFrame, holdout_start: date
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep late outcomes out of selection and early origins out of holdout."""
    boundary = pd.Timestamp(holdout_start)
    selection = forecasts.loc[forecasts["target_month"] < boundary]
    holdout = forecasts.loc[forecasts.index + pd.offsets.MonthBegin() >= boundary]
    return selection, holdout


def mean_absolute_errors(forecasts: pd.DataFrame) -> dict[str, float]:
    if forecasts.empty:
        return dict.fromkeys(MODELS, np.nan)
    return comparison_metrics(forecasts[["actual", *MODELS]])["MAE"].to_dict()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--start", type=date.fromisoformat, default=EVALUATION_START)
    parser.add_argument(
        "--holdout-start", type=date.fromisoformat, default=HOLDOUT_START
    )
    parser.add_argument("--horizons", type=int, nargs="+", default=DEFAULT_HORIZONS)
    args = parser.parse_args()
    if (
        args.start >= args.holdout_start
        or args.start.day != 1
        or args.holdout_start.day != 1
    ):
        parser.error("--start and --holdout-start must be ordered month-start dates")

    selection_rows, holdout_rows = [], []
    try:
        prices = load_matif_prices(args.db)
        # The report loader indexes each ratio by the first month after publication.
        stocks = load_wheat_revisions(args.db)["ratio"].shift(freq="-1MS")
        for months in sorted(set(args.horizons)):
            forecasts = horizon_backtest(prices, stocks, months, start=args.start)
            selection, holdout = split_evaluation(forecasts, args.holdout_start)
            earlier_mae = mean_absolute_errors(selection)
            later_mae = mean_absolute_errors(holdout)
            selected = (
                min(earlier_mae, key=earlier_mae.__getitem__)
                if not selection.empty
                else None
            )
            selection_rows.append(
                {
                    "months": months,
                    "n": len(selection),
                    **earlier_mae,
                    "selected": selected,
                }
            )
            holdout_rows.append(
                {"months": months, "n": len(holdout), **later_mae, "selected": selected}
            )
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot evaluate MATIF observations from {args.db}: {error}")
    if not any(row["n"] for row in selection_rows + holdout_rows):
        parser.error(
            "No evaluable monthly forecasts with the selected dates and horizons"
        )

    for label, rows in (("Model selection", selection_rows), ("Holdout", holdout_rows)):
        print(f"{label}, MAE ({TARGET.unit}), n = number of forecasts")
        print(
            pd.DataFrame(rows).to_string(index=False, float_format="%.2f", na_rep="—")
        )


if __name__ == "__main__":
    main()
