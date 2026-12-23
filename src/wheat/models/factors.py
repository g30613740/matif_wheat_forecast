"""Compare direct MATIF forecasts on common, chronological test samples."""

import argparse
import sqlite3
from datetime import date
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from wheat.config import TARGET
from wheat.db.schema import DB_PATH
from wheat.features.factors import FEATURE_SETS, load_factor_history
from wheat.models.forecast import write_csv

HORIZONS = range(1, 53)
START = date(2009, 1, 1)
MIN_TRAIN_MONTHS = 60
RIDGE_ALPHA = 10.0
BLOCK_SIZE = 24
SCORES_CSV = Path("data/processed/matif_factor_backtest.csv")
MODELS = {
    f"{algorithm}_{feature_set}": (algorithm, feature_set)
    for feature_set in FEATURE_SETS
    for algorithm in ("ridge", "lightgbm")
}
METHODS = ("naive", *MODELS)
CALENDAR_PERIODS = (
    ("2009–2014", "2009-01", "2014-12"),
    ("2015–2018", "2015-01", "2018-12"),
    ("2019–2021", "2019-01", "2021-12"),
    ("2022–2024", "2022-01", "2024-12"),
    ("с 2025", "2025-01", None),
)


def predict_change(
    algorithm: str, features: np.ndarray, changes: np.ndarray, current: np.ndarray
) -> float:
    if algorithm == "ridge":
        scaler = StandardScaler().fit(features)
        model = Ridge(alpha=RIDGE_ALPHA).fit(scaler.transform(features), changes)
        return float(model.predict(scaler.transform(current))[0])

    model = lgb.train(
        {
            "objective": "regression_l1",
            "learning_rate": 0.05,
            "max_depth": 2,
            "num_leaves": 4,
            "min_data_in_leaf": 15,
            "num_threads": 1,
            "deterministic": True,
            "force_col_wise": True,
            "verbosity": -1,
        },
        lgb.Dataset(features, label=changes),
        num_boost_round=30,
    )
    return float(model.predict(current, num_threads=1)[0])


class FactorModels:
    def __init__(self, history: pd.DataFrame):
        self.months = history.index
        self.prices = history["price"]
        self.features = {
            name: history.loc[:, columns].to_numpy(dtype=float)
            for name, columns in FEATURE_SETS.items()
        }
        self.complete = np.isfinite(self.features["external"]).all(axis=1)

    def _samples(self, horizon: int) -> tuple[np.ndarray, np.ndarray]:
        changes = (self.prices.shift(-horizon) - self.prices).to_numpy()
        labeled = np.flatnonzero(self.complete & np.isfinite(changes))
        return changes, labeled

    def _predict(
        self, method: str, origin: int, training: np.ndarray, changes: np.ndarray
    ) -> float:
        algorithm, feature_set = MODELS[method]
        design = self.features[feature_set]
        change = predict_change(
            algorithm, design[training], changes[training], design[[origin]]
        )
        return float(self.prices.iat[origin]) + change

    def backtest(self, horizon: int, start: date = START) -> pd.DataFrame:
        changes, labeled = self._samples(horizon)
        rows = []
        for origin in labeled[labeled >= self.months.searchsorted(pd.Timestamp(start))]:
            # A training label is known only after its target month has ended.
            stop = labeled.searchsorted(origin - horizon, side="right")
            if stop < MIN_TRAIN_MONTHS:
                continue
            training = labeled[:stop]
            target = origin + horizon
            rows.append(
                (
                    self.months[origin],
                    self.months[target],
                    self.prices.iat[target],
                    self.prices.iat[origin],
                    *(
                        self._predict(method, origin, training, changes)
                        for method in MODELS
                    ),
                )
            )
        return pd.DataFrame(
            rows, columns=["origin_month", "target_month", "actual", *METHODS]
        ).set_index("target_month")

    def forecast(self, horizon: int, method: str) -> tuple[str, float]:
        """Refit the chosen model through the last observed month."""
        origin = self.months.get_loc(self.prices.last_valid_index())
        naive = float(self.prices.iat[origin])
        if method == "naive":
            return method, naive
        changes, labeled = self._samples(horizon)
        _, feature_set = MODELS[method]
        if (
            len(labeled) < MIN_TRAIN_MONTHS
            or not np.isfinite(self.features[feature_set][origin]).all()
        ):
            return "naive", naive
        return method, self._predict(method, origin, labeled, changes)


def absolute_errors(predictions: pd.DataFrame) -> pd.DataFrame:
    return predictions.loc[:, list(METHODS)].sub(predictions["actual"], axis=0).abs()


def select_method(errors: pd.DataFrame) -> str:
    """Require strict improvement in each of the latest two full blocks."""
    if len(errors) < 2 * BLOCK_SIZE:
        return "naive"
    latest = errors.iloc[-2 * BLOCK_SIZE :]
    earlier_mae = latest.iloc[:BLOCK_SIZE].mean()
    recent_mae = latest.iloc[BLOCK_SIZE:].mean()
    eligible = (earlier_mae < earlier_mae["naive"]) & (recent_mae < recent_mae["naive"])
    if not eligible.any():
        return "naive"
    return latest.loc[:, eligible].mean().idxmin()


def score_periods(errors: pd.DataFrame, horizon: int) -> list[dict]:
    selected = select_method(errors)
    periods = [("все месяцы", errors)]
    if not errors.empty:
        periods.extend(
            (name, errors.loc[first:last]) for name, first, last in CALENDAR_PERIODS
        )
    if len(errors) >= 2 * BLOCK_SIZE:
        periods.extend(
            (
                ("предыдущие 24", errors.iloc[-2 * BLOCK_SIZE : -BLOCK_SIZE]),
                ("последние 24", errors.iloc[-BLOCK_SIZE:]),
            )
        )
    return [
        {
            "horizon": horizon,
            "period": period,
            "target_first": f"{sample.index[0]:%Y-%m}" if len(sample) else "",
            "target_last": f"{sample.index[-1]:%Y-%m}" if len(sample) else "",
            "months": len(sample),
            "method": method,
            "mae_usd_per_t": mae,
            "selected_method": selected,
        }
        for period, sample in periods
        for method, mae in sample.mean().items()
    ]


def check_error_band(predictions: pd.DataFrame, method: str) -> dict:
    """Measure coverage using only signed errors known at each forecast origin."""
    errors = predictions["actual"] - predictions[method]
    known = errors.expanding(min_periods=BLOCK_SIZE)
    bounds = pd.DataFrame({"lower": known.quantile(0.1), "upper": known.quantile(0.9)})
    bounds = bounds.reindex(predictions["origin_month"], method="ffill")
    bounds.index = errors.index
    latest = errors.quantile([0.1, 0.9])
    return {
        "method": method,
        "q10": latest.loc[0.1],
        "q90": latest.loc[0.9],
        "covered": int(errors.between(bounds["lower"], bounds["upper"]).sum()),
        "evaluated": int(bounds["lower"].count()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DB_PATH)
    parser.add_argument("--output", type=Path, default=SCORES_CSV)
    args = parser.parse_args()
    if args.output.resolve() == args.db.resolve():
        parser.error("Укажите для CSV путь, отличный от пути базы данных")
    try:
        models = FactorModels(load_factor_history(args.db))
        long_horizon = max(HORIZONS)
        predictions = {horizon: models.backtest(horizon) for horizon in HORIZONS}
        scores = pd.DataFrame(
            [
                row
                for horizon, sample in predictions.items()
                for row in score_periods(absolute_errors(sample), horizon)
            ]
        )
        write_csv(
            args.output,
            scores.columns,
            scores.astype(object)
            .where(scores.notna(), None)
            .itertuples(index=False, name=None),
        )
    except (sqlite3.Error, OSError, ValueError) as error:
        parser.error(str(error))

    for horizon in (16, long_horizon):
        sample = scores.loc[scores["horizon"] == horizon]
        errors = sample.pivot(index="period", columns="method", values="mae_usd_per_t")
        periods = sample.drop_duplicates("period").set_index("period")
        table = periods[["target_first", "target_last", "months"]].join(
            errors[list(METHODS)]
        )
        print(
            f"Горизонт {horizon} мес., MAE ({TARGET.unit}), выбран {sample['selected_method'].iat[0]}"
        )
        print(table.to_string(float_format="%.2f", na_rep="—"))
    long_predictions = predictions[long_horizon]
    selected = select_method(absolute_errors(long_predictions))
    methods = dict.fromkeys(("naive", selected))
    bands = pd.DataFrame(check_error_band(long_predictions, method) for method in methods)
    print(
        f"Горизонт {long_horizon} мес., квантили ошибок (факт минус прогноз, {TARGET.unit}). "
        f"Проверка покрытия с минимум {BLOCK_SIZE} известных ошибок на дату выпуска."
    )
    print(bands.to_string(index=False, float_format="%.2f", na_rep="—"))
    print(f"Итоговая таблица — {args.output}")


if __name__ == "__main__":
    main()
