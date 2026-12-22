import pandas as pd

from wheat.models import factors
from wheat.models.model_comparison import (
    ANNUAL_HORIZONS,
    annual_cases,
    replay_selection,
)


def test_model_choice_waits_for_the_target_month(monkeypatch):
    monkeypatch.setattr(factors, "BLOCK_SIZE", 1)
    forecast = pd.DataFrame(
        {
            "origin_month": pd.date_range("2020-01-01", periods=4, freq="MS"),
            "actual": [100, 100, 100, 120],
            "naive": [120, 120, 120, 120],
            "alternative": [100, 100, 100, 100],
        },
        index=pd.date_range("2020-03-01", periods=4, freq="MS"),
    )
    estimate, method = replay_selection(forecast, ["naive", "alternative"])
    assert method.tolist() == ["naive", "naive", "naive", "alternative"]
    assert estimate.tolist() == [120, 120, 120, 100]


def test_annual_score_requires_all_months_from_the_same_august():
    cases = pd.DataFrame(
        {
            "origin_month": pd.Timestamp("2020-08-01"),
            "actual": list(range(100, 112)),
            "naive": 110,
            "horizon": ANNUAL_HORIZONS,
        },
        index=pd.date_range("2022-01-01", periods=12, freq="MS"),
    )
    annual = annual_cases(cases, ["naive"])
    assert annual.index.tolist() == [pd.Timestamp("2022-12-01")]
    assert annual.at[pd.Timestamp("2022-12-01"), "actual"] == 105.5
    assert annual_cases(cases.iloc[1:], ["naive"]).empty
