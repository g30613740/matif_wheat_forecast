import numpy as np
import pandas as pd

from wheat.db.schema import OBSERVATION_COLUMNS, upsert_observations
from wheat.db.wasde import Vintage, store_wasde
from wheat.features.factors import FEATURE_SETS, load_factor_history
from wheat.models import factors
from wheat.models.factors import METHODS, FactorModels, check_error_band, select_method


def test_factor_cutoffs_exclude_later_reports_and_unreleased_months(tmp_path):
    db = tmp_path / "wheat.sqlite3"
    rows = [
        ("matif_wheat", "2026-07-01", 250, "USD/t", False),
        ("matif_wheat", "2026-08-01", 260, "USD/t", False),
        ("brent", "2026-07-01", 80, "USD/bbl", False),
        ("brent", "2026-07-01", 99, "USD/bbl", True),
        ("brent", "2026-08-01", 90, "USD/bbl", False),
    ]
    source = ("file:///source", "2026-12-01")
    upsert_observations(
        pd.DataFrame([(*row, *source) for row in rows], columns=OBSERVATION_COLUMNS), db
    )
    store_wasde(
        [
            Vintage(
                "wheat_stocks_to_use", 2025, "2026-07-31", "estimated", 30, 200, *source
            ),
            Vintage(
                "wheat_stocks_to_use", 2026, "2026-07-31", "projected", 40, 200, *source
            ),
        ],
        db,
    )
    before = load_factor_history(db)
    assert before.at["2026-08-01", "brent"] == 80
    assert before.at["2026-08-01", "wheat_stocks_to_use"] == 20
    store_wasde(
        [
            Vintage(
                "wheat_stocks_to_use", 2026, "2026-08-31", "projected", 60, 200, *source
            ),
        ],
        db,
    )
    after = load_factor_history(db)
    pd.testing.assert_series_equal(before.loc["2026-07-01"], after.loc["2026-07-01"])
    assert after.at["2026-08-01", "wheat_stocks_to_use"] == 30


def test_backtest_prices_do_not_depend_on_labels_after_origin():
    months = pd.date_range("2000-01-01", periods=100, freq="MS")
    time = np.arange(len(months))
    history = pd.DataFrame(
        {
            name: 100 + time + 10 * np.sin(time)
            for name in ("price", *FEATURE_SETS["external"])
        },
        index=months,
    )
    origin = months[75]
    horizon = 16
    target = months[75 + horizon]
    before = FactorModels(history).backtest(horizon, origin.date()).loc[target]
    history.loc[months[76] :, "price"] += 50
    after = FactorModels(history).backtest(horizon, origin.date()).loc[target]
    assert before["actual"] != after["actual"]
    pd.testing.assert_series_equal(before[list(METHODS)], after[list(METHODS)])


def test_selection_requires_two_full_blocks_with_strict_improvement():
    errors = pd.DataFrame(10.0, index=range(48), columns=METHODS)
    errors["ridge_matif"] = 8.0
    errors["lightgbm_matif"] = 7.0
    errors.loc[:23, "lightgbm_support"] = 0.0
    assert select_method(errors.iloc[1:]) == "naive"
    assert select_method(errors) == "lightgbm_matif"
    errors.loc[24:, "lightgbm_matif"] = 10.0
    assert select_method(errors) == "ridge_matif"
    errors.loc[:23, "ridge_matif"] = 10.0
    assert select_method(errors) == "naive"


def test_error_band_excludes_unfinished_targets(monkeypatch):
    monkeypatch.setattr(factors, "BLOCK_SIZE", 2)
    targets = pd.date_range("2020-01-01", periods=6, freq="MS")
    predictions = pd.DataFrame(
        {
            "origin_month": targets - pd.offsets.MonthBegin(2),
            "actual": [100, 100, 200, 200, 200, 200],
            "naive": 100,
        },
        index=targets,
    )
    assert check_error_band(predictions, "naive") == {
        "method": "naive",
        "q10": 0.0,
        "q90": 100.0,
        "covered": 1,
        "evaluated": 3,
    }
