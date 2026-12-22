"""Share Ridge coefficients across nearby MATIF forecast horizons."""

import numpy as np
from sklearn.linear_model import Ridge
from sklearn.preprocessing import StandardScaler

from wheat.models.factors import MIN_TRAIN_MONTHS, RIDGE_ALPHA


def pooled_ridge_path(
    prices: np.ndarray, features: np.ndarray, horizons: np.ndarray
) -> np.ndarray:
    """Train on completed origin/target pairs within the supplied price prefix."""
    origin = len(prices) - 1
    result = np.full(len(horizons), np.nan)
    if not np.isfinite(features[origin]).all():
        return result

    bases = np.flatnonzero(np.isfinite(features).all(axis=1) & np.isfinite(prices))
    candidates = bases[:, None] + horizons
    eligible = (candidates <= origin) & np.isfinite(
        prices[np.minimum(candidates, origin)]
    )
    base_rows, horizon_rows = np.nonzero(eligible)
    counts = np.bincount(base_rows, minlength=len(bases))
    if eligible[:, -1].sum() < MIN_TRAIN_MONTHS:
        return result

    # Each historical origin has total weight one even when it supplies many horizons.
    weights = 1 / counts[base_rows]
    train_bases = bases[base_rows]
    changes = prices[candidates[base_rows, horizon_rows]] - prices[train_bases]
    scaled_horizons = (horizons - horizons.mean()) / horizons.std()
    time = scaled_horizons[horizon_rows, None]
    values = features[train_bases]
    train = np.column_stack((values, time, values * time))
    current = np.broadcast_to(features[origin], (len(horizons), features.shape[1]))
    current_time = scaled_horizons[:, None]
    test = np.column_stack((current, current_time, current * current_time))
    scaler = StandardScaler().fit(train, sample_weight=weights)
    model = Ridge(alpha=RIDGE_ALPHA).fit(
        scaler.transform(train), changes, sample_weight=weights
    )
    return prices[origin] + model.predict(scaler.transform(test))
