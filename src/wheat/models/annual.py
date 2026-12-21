"""Evaluate calendar-year MATIF averages forecast using data through August."""

import argparse
import sqlite3
from pathlib import Path

import pandas as pd

from wheat.config import TARGET
from wheat.db.prices import load_matif_prices
from wheat.db.schema import DB_PATH
from wheat.models.train import HOLDOUT_START, comparison_metrics

ORIGIN_MONTH = 8
LEAD_YEARS = range(5)
MODELS = ("naive", "mean12", "mean36")


def annual_backtest(prices: pd.Series, lead_years: int) -> pd.DataFrame:
    """For each August, predict a calendar-year average using only known prices."""
    if lead_years < 0:
        raise ValueError("The target year cannot precede the origin year")

    prices = prices.asfreq("MS")
    august = prices.index.month == ORIGIN_MONTH
    estimates = pd.DataFrame(
        {
            "naive": prices,
            "mean12": prices.rolling(12).mean(),
            "mean36": prices.rolling(36).mean(),
        }
    ).loc[august]
    estimates.index = estimates.index.year.rename("origin_year")

    years = prices.groupby(prices.index.year)
    full_year_means = years.mean().where(years.count() == 12)
    target_years = estimates.index + lead_years
    if lead_years == 0:
        known_months = prices.loc[prices.index.month <= ORIGIN_MONTH]
        year_to_date = known_months.groupby(known_months.index.year).sum(
            min_count=ORIGIN_MONTH
        )
        estimates = (
            estimates.mul(12 - ORIGIN_MONTH)
            .add(year_to_date.reindex(estimates.index), axis=0)
            .div(12)
        )

    estimates.insert(0, "target_year", target_years)
    estimates.insert(1, "actual", full_year_means.reindex(target_years).to_numpy())
    return estimates.dropna()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    args = parser.parse_args()
    try:
        prices = load_matif_prices(args.db)
        forecasts = [annual_backtest(prices, lead) for lead in LEAD_YEARS]
    except (sqlite3.Error, ValueError) as error:
        parser.error(f"Cannot evaluate MATIF observations from {args.db}: {error}")
    if not any(not frame.empty for frame in forecasts):
        parser.error("No evaluable annual forecasts in the MATIF history")

    print(f"Calendar-year MATIF forecasts issued with August data, MAE ({TARGET.unit})")
    print("Lead = target year minus origin year; n = complete target years")
    boundary = HOLDOUT_START.year
    rows = []
    for lead, frame in zip(LEAD_YEARS, forecasts):
        selection = frame.loc[frame["target_year"] < boundary]
        holdout = frame.loc[frame.index >= boundary]
        selected = "—"
        for label, sample in (("Selection", selection), ("Holdout", holdout)):
            scores = {}
            years = "—"
            if not sample.empty:
                scores = comparison_metrics(sample[["actual", *MODELS]])[
                    "MAE"
                ].to_dict()
                if label == "Selection":
                    selected = min(scores, key=scores.__getitem__)
                years = f"{sample['target_year'].min()}–{sample['target_year'].max()}"
            rows.append(
                {
                    "lead": lead,
                    "sample": label,
                    "target years": years,
                    "n": len(sample),
                    **scores,
                    "selected": selected,
                }
            )
    print(pd.DataFrame(rows).to_string(index=False, float_format="%.2f", na_rep="—"))


if __name__ == "__main__":
    main()
