"""Compare USD price forecasts with separate wheat and exchange-rate forecasts."""

import argparse
import sqlite3
from datetime import date
from pathlib import Path

import pandas as pd

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices, load_monthly_prices
from wheat.db.schema import DB_PATH
from wheat.models.horizons import DEFAULT_HORIZONS, split_evaluation
from wheat.models.train import EVALUATION_START, HOLDOUT_START, comparison_metrics

AVERAGE_MONTHS = 36
MODELS = ("naive", "usd36", "eur36", "fx36", "eur_fx36")


def currency_backtest(
    prices: pd.Series, rates: pd.Series, months: int, *, start: date = EVALUATION_START
) -> pd.DataFrame:
    """Use exchange rates through the origin month; target prices are for scoring."""
    if months < 1:
        raise ValueError("Forecast horizons must be positive calendar months")
    prices = prices.asfreq("MS")
    rates = rates.reindex(prices.index).where(lambda rate: rate.gt(0))
    euro_prices = prices / rates
    euro_average = euro_prices.rolling(AVERAGE_MONTHS).mean()
    rate_average = rates.rolling(AVERAGE_MONTHS).mean()
    forecasts = pd.DataFrame(
        {
            "target_month": prices.index + pd.offsets.MonthBegin(months),
            "actual": prices.shift(-months),
            "naive": prices,
            "usd36": prices.rolling(AVERAGE_MONTHS).mean(),
            "eur36": euro_average * rates,
            "fx36": euro_prices * rate_average,
            "eur_fx36": euro_average * rate_average,
        },
        index=prices.index,
    )
    first_origin = pd.Timestamp(start) - pd.offsets.MonthBegin()
    return forecasts.loc[first_origin:].dropna()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--start", type=date.fromisoformat, default=EVALUATION_START)
    parser.add_argument(
        "--holdout-start", type=date.fromisoformat, default=HOLDOUT_START
    )
    parser.add_argument("--horizons", type=int, nargs="+", default=DEFAULT_HORIZONS)
    parser.add_argument(
        "--origin-month",
        type=int,
        choices=range(1, 13),
        metavar="1..12",
        help="only evaluate forecasts based on data through this calendar month",
    )
    args = parser.parse_args()
    if (
        args.start >= args.holdout_start
        or args.start.day != 1
        or args.holdout_start.day != 1
    ):
        parser.error("--start and --holdout-start must be ordered month-start dates")

    tables = {"Model selection": [], "Holdout": []}
    try:
        prices = load_matif_prices(args.db)
        rates = load_monthly_prices("eur_usd", args.db)
        for months in sorted(set(args.horizons)):
            forecasts = currency_backtest(prices, rates, months, start=args.start)
            if args.origin_month is not None:
                forecasts = forecasts.loc[forecasts.index.month == args.origin_month]
            selected = "—"
            for label, sample in zip(
                tables, split_evaluation(forecasts, args.holdout_start), strict=True
            ):
                scores = dict.fromkeys(MODELS, float("nan"))
                if not sample.empty:
                    mae = comparison_metrics(sample[["actual", *MODELS]])["MAE"]
                    scores = mae.to_dict()
                    if label == "Model selection":
                        selected = mae.idxmin()
                tables[label].append(
                    {"months": months, "n": len(sample), **scores, "selected": selected}
                )
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot evaluate EUR/USD and MATIF from {args.db}: {error}")
    if not any(row["n"] for table in tables.values() for row in table):
        parser.error("No evaluable MATIF and EUR/USD observations")

    for label, rows in tables.items():
        print(f"{label}, MAE ({TARGET.unit}), n = number of forecasts")
        print(
            pd.DataFrame(rows).to_string(index=False, float_format="%.2f", na_rep="—")
        )


if __name__ == "__main__":
    main()
