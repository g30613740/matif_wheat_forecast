from datetime import date

import numpy as np
import pandas as pd

from wheat.models.train import MODELS, walk_forward


def test_walk_forward_uses_only_earlier_months_and_skips_gaps():
    dates = pd.date_range("2000-01-01", "2008-12-01", freq="MS")
    prices = pd.Series(150 + np.cumsum(np.resize([2, -1, 4], len(dates))), index=dates)
    prices = prices.drop(pd.Timestamp("2007-01-01"))
    start = date(2006, 1, 1)

    forecasts = walk_forward(prices, start=start)
    assert forecasts.index[0] == pd.Timestamp(start)
    assert forecasts.loc["2007-01":"2007-06"].index.tolist() == [
        pd.Timestamp("2007-06-01"),
    ]
    assert forecasts.loc["2006-01-01", "naive"] == prices.loc["2005-12-01"]
    np.testing.assert_allclose(forecasts["ar3"], forecasts["actual"])

    changed = prices.copy()
    changed.loc["2006-03-01":] += 50
    updated = walk_forward(changed, start=start)
    pd.testing.assert_frame_equal(
        forecasts.loc[:"2006-03", list(MODELS)], updated.loc[:"2006-03", list(MODELS)]
    )
    assert forecasts.loc["2006-03-01", "actual"] != updated.loc["2006-03-01", "actual"]
