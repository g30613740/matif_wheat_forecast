"""Compare MATIF candidates and replay model selection at past release dates."""

import argparse
import sqlite3
from pathlib import Path

import numpy as np
import pandas as pd

from wheat.db.prices import load_monthly_prices
from wheat.db.schema import DB_PATH
from wheat.features.factors import load_factor_history
from wheat.models.annual import ORIGIN_MONTH
from wheat.models.factors import METHODS, START, FactorModels, select_method
from wheat.models.forecast import write_csv
from wheat.models.pooled_ridge import pooled_ridge_path
from wheat.models.time_series import PATH_METHODS, currency_averages, fit_paths
from wheat.models.train import HOLDOUT_START

ANNUAL_HORIZONS = np.arange(25 - ORIGIN_MONTH, 37 - ORIGIN_MONTH)
HORIZONS = np.array(sorted({16, 36, 52, *ANNUAL_HORIZONS}))
SCORE_CSV = Path("data/processed/matif_model_comparison.csv")
LATEST_CSV = Path("data/processed/matif_candidate_forecasts.csv")


def replay_selection(
    forecasts: pd.DataFrame, methods: list[str]
) -> tuple[pd.Series, pd.Series]:
    """Score only earlier forecasts whose target is known at the issue month."""
    errors = forecasts[methods].sub(forecasts["actual"], axis=0).abs()
    choices = pd.Series(
        [select_method(errors.loc[:origin]) for origin in forecasts["origin_month"]],
        index=forecasts.index,
    )
    estimates = [
        row[method]
        for (_, row), method in zip(forecasts.iterrows(), choices, strict=True)
    ]
    return pd.Series(estimates, index=forecasts.index), choices


def annual_cases(monthly: pd.DataFrame, methods: list[str]) -> pd.DataFrame:
    """Compare complete January–December paths issued in one August."""
    months = monthly.loc[
        monthly["origin_month"].dt.month.eq(ORIGIN_MONTH)
        & monthly["horizon"].isin(ANNUAL_HORIZONS)
    ]
    grouped = months.assign(target_month=months.index).groupby("origin_month")
    counts = grouped["horizon"].agg(["size", "nunique"])
    complete = counts.index[counts.eq(12).all(axis=1)]
    years = grouped[["actual", *methods]].mean().loc[complete].reset_index()
    years.index = pd.DatetimeIndex(grouped["target_month"].max().loc[complete])
    return years


def comparable_forecasts(
    models: FactorModels, rates: pd.Series
) -> tuple[dict[int, pd.DataFrame], pd.DataFrame]:
    prices = models.prices
    observed = prices.notna()
    latest = prices.last_valid_index()
    averages = currency_averages(prices, rates)
    prefixes_start = pd.Series(prices.index.where(~observed)).ffill()
    external = models.features["external"]
    paths = {}
    for origin in np.flatnonzero(observed & (prices.index >= pd.Timestamp(START))):
        when = prices.index[origin]
        missing = prefixes_start.iat[origin]
        prefix = prices.iloc[: origin + 1]
        if pd.notna(missing):
            prefix = prefix.loc[missing + pd.offsets.MonthBegin() :]
        if len(prefix) < 36 or averages.loc[when].isna().any():
            continue
        path = fit_paths(prefix, averages.loc[when], HORIZONS)
        pooled = pooled_ridge_path(
            prices.to_numpy()[: origin + 1], external[: origin + 1], ANNUAL_HORIZONS
        )
        path["ridge_pooled"] = pd.Series(pooled, index=ANNUAL_HORIZONS)
        paths[when] = path

    if latest not in paths:
        raise ValueError("Недостаточно данных для сравнения на последнюю дату")
    paths = pd.concat(paths, names=["origin_month"])
    latest_path = paths.xs(latest).copy()
    latest_path.insert(0, "origin_month", latest)
    samples = {}
    for horizon in HORIZONS:
        base = models.backtest(int(horizon))
        base["current_rule"], _ = replay_selection(base, list(METHODS))
        candidates = [*METHODS, *PATH_METHODS]
        if horizon in ANNUAL_HORIZONS:
            candidates.append("ridge_pooled")
        forecasts = base.join(paths.xs(horizon, level="horizon"), on="origin_month")
        forecasts = forecasts.dropna(subset=candidates)
        forecasts["expanded_rule"], _ = replay_selection(forecasts, candidates)
        samples[horizon] = forecasts[
            ["origin_month", "actual", *candidates, "current_rule", "expanded_rule"]
        ]
        latest_method = select_method(
            forecasts[candidates].sub(forecasts["actual"], axis=0).abs()
        )
        for method in METHODS:
            _, estimate = models.forecast(int(horizon), method)
            latest_path.loc[horizon, method] = estimate
        latest_path.loc[horizon, "selected_method"] = latest_method
        latest_path.loc[horizon, "selected_price"] = latest_path.loc[
            horizon, latest_method
        ]
    latest_path["target_month"] = [
        latest + pd.offsets.MonthBegin(int(horizon)) for horizon in latest_path.index
    ]
    return samples, latest_path


def score_cases(forecasts: pd.DataFrame, scope: str, horizon: int) -> list[dict]:
    methods = forecasts.columns.difference(["actual", "origin_month"], sort=False)
    cutoff = pd.Timestamp(HOLDOUT_START)
    periods = {
        "all": forecasts,
        "known_before_2022": forecasts.loc[forecasts.index < cutoff],
        "issued_from_2022": forecasts.loc[forecasts["origin_month"] >= cutoff],
    }
    if scope.endswith("monthly") and len(forecasts) >= 48:
        periods.update(
            previous_24=forecasts.iloc[-48:-24], last_24=forecasts.iloc[-24:]
        )
    return [
        {
            "scope": scope,
            "horizon_months": horizon,
            "period": period,
            "origin_first": sample["origin_month"].min(),
            "origin_last": sample["origin_month"].max(),
            "target_first": sample.index.min(),
            "target_last": sample.index.max(),
            "count": len(sample),
            "method": method,
            "mae_usd_per_t": mae,
        }
        for period, sample in periods.items()
        for method, mae in sample[methods]
        .sub(sample["actual"], axis=0)
        .abs()
        .mean()
        .items()
    ]


def save_frame(frame: pd.DataFrame, output: Path) -> None:
    values = frame.astype(object).where(frame.notna(), None)
    write_csv(output, values.columns, values.itertuples(index=False, name=None))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--scores", type=Path, default=SCORE_CSV)
    parser.add_argument("--latest", type=Path, default=LATEST_CSV)
    args = parser.parse_args()
    if len({path.resolve() for path in (args.db, args.scores, args.latest)}) != 3:
        parser.error("Укажите разные пути для базы и результатов сравнения")
    try:
        models = FactorModels(load_factor_history(args.db))
        rates = load_monthly_prices("eur_usd", args.db)
        samples, latest = comparable_forecasts(models, rates)
        annual_parts = [
            samples[horizon].assign(horizon=horizon) for horizon in ANNUAL_HORIZONS
        ]
        methods = list(
            samples[ANNUAL_HORIZONS[0]].columns.difference(
                ["origin_month", "actual"], sort=False
            )
        )
        annual = annual_cases(pd.concat(annual_parts), methods)
        scores = [
            row
            for horizon, sample in samples.items()
            for row in score_cases(sample, "monthly", horizon)
        ]
        scores.extend(score_cases(annual, "annual", 0))
        results = pd.DataFrame(scores)
        save_frame(results, args.scores)
        save_frame(latest.reset_index(), args.latest)
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))
    print(f"Ошибки прогнозов MATIF — {args.scores}")
    print(f"Прогнозы кандидатов на последнюю дату — {args.latest}")


if __name__ == "__main__":
    main()
