"""Backtest the MATIF futures curve and the spread to the next harvest."""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

import numpy as np
import pandas as pd

from wheat.collectors.matif_futures import SERIES_PREFIX
from wheat.db.prices import load_monthly_prices
from wheat.db.schema import DB_PATH
from wheat.features.factors import load_factor_history
from wheat.models.factors import (
    METHODS,
    MIN_TRAIN_MONTHS,
    START,
    FactorModels,
    predict_change,
)
from wheat.models.model_comparison import (
    ANNUAL_HORIZONS,
    HORIZONS,
    annual_cases,
    replay_selection,
    save_frame,
    score_cases,
)
from wheat.models.time_series import currency_averages

SCORE_CSV = Path("data/processed/matif_futures_comparison.csv")
QUOTE_METHODS = ["naive", "futures_quote"]
QUOTE_CANDIDATES = [*METHODS, "eur36", "futures_quote"]
QUOTE_COMMON_METHODS = [*QUOTE_CANDIDATES, "current_rule", "curve_rule"]
SPREAD_METHODS = [
    "naive",
    "ridge_external",
    "ridge_spread",
    "lightgbm_external",
    "lightgbm_spread",
]


def load_settlements(db: Path) -> pd.DataFrame:
    uri = f"{db.resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        rows = pd.read_sql_query(
            """
            SELECT date, series_id, value FROM observations
            WHERE series_id GLOB ? AND is_forecast = 0 AND unit = 'EUR/t'
            ORDER BY date, series_id
            """,
            connection,
            params=(f"{SERIES_PREFIX}*",),
            parse_dates=["date"],
        )
    if rows.empty:
        raise ValueError(
            "Нет котировок по срокам поставки. Выполните make collect-matif-futures."
        )
    rows["delivery"] = pd.to_datetime(
        rows.pop("series_id").str.removeprefix(SERIES_PREFIX), format="%Y_%m"
    )
    return rows


def monthly_curves(
    quotes: pd.DataFrame, rates: pd.Series, months: pd.DatetimeIndex
) -> pd.DataFrame:
    """Keep the last curve at least seven calendar days before month-end."""
    origin = quotes["date"].dt.to_period("M").dt.to_timestamp()
    cutoff = origin + pd.offsets.MonthEnd() - pd.Timedelta(days=7)
    available = quotes.loc[quotes["date"].le(cutoff)].assign(origin_month=origin)
    last_day = available.groupby("origin_month")["date"].transform("max")
    available = available.loc[available["date"].eq(last_day)]
    available = available.loc[available["delivery"].gt(available["origin_month"])]
    rates = rates.reindex(months).where(lambda values: values.gt(0)).shift(1)
    rows = []
    for when, group in available.groupby("origin_month"):
        if when not in months:
            continue
        curve = group.set_index("delivery")["value"].sort_index()
        maturities = curve.index.to_period("M").asi8
        delivery = curve.index[0]
        harvest_year = delivery.year + (delivery.month >= 8)
        next_harvest = curve.loc[f"{harvest_year}-08" : f"{harvest_year}-11"]
        row = {"origin_month": when, "spread_eur": np.nan}
        if not next_harvest.empty:
            row["spread_eur"] = next_harvest.iat[0] - curve.iat[0]
        for horizon in HORIZONS:
            target = when.to_period("M").ordinal + int(horizon)
            index = maturities.searchsorted(target)
            # Use at most the next three months of delivery; leave uncovered maturities empty.
            if index < len(curve) and maturities[index] - target <= 3:
                row[horizon] = curve.iat[index] * rates.loc[when]
        rows.append(row)
    return (
        pd.DataFrame(rows, columns=["origin_month", "spread_eur", *HORIZONS])
        .set_index("origin_month")
        .reindex(months)
    )


def paired_spread_backtest(
    models: FactorModels, spread: pd.Series, horizon: int
) -> pd.DataFrame:
    """Keep base and extended models on identical training and scoring dates."""
    prices = models.prices.to_numpy()
    changes = (models.prices.shift(-horizon) - models.prices).to_numpy()
    base = models.features["external"]
    extended = np.column_stack((base, spread.reindex(models.months).to_numpy()))
    labeled = np.flatnonzero(np.isfinite(extended).all(axis=1) & np.isfinite(changes))
    start = models.months.searchsorted(pd.Timestamp(START))
    rows = []
    for origin in labeled[labeled >= start]:
        training = labeled[: labeled.searchsorted(origin - horizon, side="right")]
        if len(training) < MIN_TRAIN_MONTHS:
            continue
        target = origin + horizon
        forecasts = [
            prices[origin]
            + predict_change(
                name, design[training], changes[training], design[[origin]]
            )
            for name in ("ridge", "lightgbm")
            for design in (base, extended)
        ]
        rows.append(
            (
                models.months[origin],
                models.months[target],
                prices[target],
                prices[origin],
                *forecasts,
            )
        )
    return (
        pd.DataFrame(
            rows, columns=["origin_month", "target_month", "actual", *SPREAD_METHODS]
        )
        .astype({"origin_month": "datetime64[ns]", "target_month": "datetime64[ns]"})
        .set_index("target_month")
    )


def evaluate(
    models: FactorModels, curves: pd.DataFrame, rates: pd.Series
) -> pd.DataFrame:
    scores = []
    quote_parts = []
    quote_common_parts = []
    spread_parts = []
    prices = models.prices
    eur36 = currency_averages(prices, rates)["eur36"]
    for horizon in HORIZONS:
        quote = (
            pd.DataFrame(
                {
                    "origin_month": prices.index,
                    "actual": prices.shift(-horizon),
                    "naive": prices,
                    "futures_quote": curves[horizon],
                }
            )
            .loc[pd.Timestamp(START) :]
            .dropna()
        )
        quote.index = pd.DatetimeIndex(
            quote["origin_month"] + pd.offsets.MonthBegin(int(horizon)),
            name="target_month",
        )
        base = models.backtest(int(horizon))
        base["current_rule"], _ = replay_selection(base, list(METHODS))
        common = base.join(quote["futures_quote"]).dropna()
        common["eur36"] = common["origin_month"].map(eur36)
        common = common.dropna(subset=["eur36"])
        common["curve_rule"], _ = replay_selection(common, QUOTE_CANDIDATES)
        spread = paired_spread_backtest(models, curves["spread_eur"], int(horizon))
        scores.extend(score_cases(quote, "quote_monthly", horizon))
        scores.extend(score_cases(common, "quote_common_monthly", horizon))
        scores.extend(score_cases(spread, "spread_monthly", horizon))
        if horizon in ANNUAL_HORIZONS:
            quote_parts.append(quote.assign(horizon=horizon))
            quote_common_parts.append(common.assign(horizon=horizon))
            spread_parts.append(spread.assign(horizon=horizon))
    for scope, parts, methods in (
        ("quote_annual", quote_parts, QUOTE_METHODS),
        ("quote_common_annual", quote_common_parts, QUOTE_COMMON_METHODS),
        ("spread_annual", spread_parts, SPREAD_METHODS),
    ):
        annual = annual_cases(pd.concat(parts), methods)
        scores.extend(score_cases(annual, scope, 0))
    return pd.DataFrame(scores)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--scores", type=Path, default=SCORE_CSV)
    args = parser.parse_args()
    if args.db.resolve() == args.scores.resolve():
        parser.error("Укажите разные пути для базы и результатов сравнения")
    try:
        models = FactorModels(load_factor_history(args.db))
        quotes = load_settlements(args.db)
        rates = load_monthly_prices("eur_usd", args.db)
        curves = monthly_curves(quotes, rates, models.months)
        scores = evaluate(models, curves, rates)
        save_frame(scores, args.scores)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Ошибки прогнозов с кривой и спредом MATIF — {args.scores}")


if __name__ == "__main__":
    main()
