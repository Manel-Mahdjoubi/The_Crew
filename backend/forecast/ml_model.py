"""
Machine-learning alternative for the activity forecast (extension E1):
gradient boosting (scikit-learn HistGradientBoostingRegressor, Poisson loss).

It is compared with the Gamma-Poisson model (model.py) in the same rolling
backtest. The selection rule in forecast.py picks the more accurate one.

What it learns
--------------
For a forecast origin T, one training row = (merchant m, training origin o,
horizon h). Its target is the count of m on day o+h, and its features are
known at o:

- level_28, level_7   mean of m's normal days over the last 28 / 7 days up to o
- weekday_mean_4      mean of m's normal days on the target weekday, last 4 weeks up to o
- target_dow          weekday of o+h (categorical)
- horizon             h, 1..7
- history_days        days of history of m up to o, capped at 60
- category            m's merchant category (categorical)

Rules that keep it honest and comparable with the Gamma-Poisson model:
- Only days <= T are used, and training targets o+h are <= T.
- "Normal" days are the same as for the Gamma-Poisson fit at T. Its
  `excluded` days (labels, detector flags, unusual counts) and public
  holidays are never targets and never enter the features.
- Holidays get the same network holiday factor as the Gamma-Poisson model.
  There is only one holiday in the data, too few for a tree to learn.
- There is no "current inactivity" feature: like the Gamma-Poisson model, it
  forecasts expected *normal* activity (D-034).
- The hyperparameters are fixed below and were not tuned on the backtest.

Intervals: a Negative-Binomial distribution around the predicted mean, with
dispersion measured on the training rows (variance = dispersion x mean,
floor 1 = Poisson).
"""

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import HistGradientBoostingRegressor

import model as fm

NAME = "gradient_boosting"
PARAMS = dict(loss="poisson", max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=40,
              l2_regularization=1.0, early_stopping=False, random_state=0)
FEATURES = ["level_28", "level_7", "weekday_mean_4", "target_dow", "horizon", "history_days", "category"]
CATEGORICAL = ["target_dow", "category"]
MIN_HISTORY = 14       # a training origin needs this many days of history
HISTORY_CAP = 60
HORIZON = 7


def _matrices(history, base_fit):
    """Dates x merchants arrays of counts, the normal-day mask and the features at every origin."""
    counts = history.pivot(index="date", columns="merchant_id", values="count").sort_index()
    dates, merchants = counts.index, counts.columns
    excluded = pd.MultiIndex.from_frame(base_fit.excluded[["merchant_id", "date"]])
    flagged = pd.Series(pd.MultiIndex.from_frame(history[["merchant_id", "date"]]).isin(excluded), index=history.index)
    usable = (~history["is_holiday"] & ~flagged).to_numpy()
    normal = (history.assign(normal=usable).pivot(index="date", columns="merchant_id", values="normal")
              .reindex(index=dates, columns=merchants).eq(True))
    clean = counts.where(normal)

    level_28 = clean.rolling(28, min_periods=3).mean()
    level_7 = clean.rolling(7, min_periods=1).mean()
    dow = dates.dayofweek
    weekday = np.stack([clean[dow == k].reindex(dates).rolling(28, min_periods=1).mean().to_numpy() for k in range(7)])

    category = base_fit.merchants["merchant_category"].reindex(merchants)
    # A merchant without 3 normal days yet takes its category's median level.
    fallback = level_28.T.groupby(category.to_numpy()).transform("median").T
    level_28 = level_28.fillna(fallback)

    codes = {c: i for i, c in enumerate(sorted(category.unique()))}
    present = counts.notna().to_numpy()
    return dict(
        dates=dates, merchants=merchants, dow=np.asarray(dow), counts=counts.to_numpy(), normal=normal.to_numpy(),
        present=present, level_28=level_28.to_numpy(), level_7=level_7.to_numpy(), weekday=weekday,
        history_days=np.minimum(np.cumsum(present, axis=0), HISTORY_CAP).astype(float),
        category=np.array([codes[c] for c in category], dtype=float),
    )


def _features(m, positions, horizon, target_dow):
    """Feature rows (len(positions) * n_merchants) for origins `positions` and one horizon."""
    n = len(m["merchants"])
    k = np.broadcast_to(np.asarray(target_dow)[:, None], (len(positions), n))
    return pd.DataFrame({
        "level_28": m["level_28"][positions].ravel(),
        "level_7": m["level_7"][positions].ravel(),
        "weekday_mean_4": m["weekday"][k.ravel(), np.repeat(positions, n), np.tile(np.arange(n), len(positions))],
        "target_dow": k.ravel().astype(float),
        "horizon": float(horizon),
        "history_days": m["history_days"][positions].ravel(),
        "category": np.tile(m["category"], len(positions)),
    })


def training_rows(history, base_fit, horizon=HORIZON):
    """Every (merchant, origin, horizon) row whose target day is <= the last day of `history`."""
    return _training_rows(_matrices(history, base_fit), horizon)


def _training_rows(m, horizon):
    last = len(m["dates"]) - 1
    parts = []
    for h in range(1, horizon + 1):
        positions = np.arange(MIN_HISTORY - 1, last - h + 1)
        if not len(positions):
            continue
        targets = positions + h
        frame = _features(m, positions, h, m["dow"][targets])
        frame["target"] = m["counts"][targets].ravel()
        frame["origin"] = np.repeat(m["dates"][positions], len(m["merchants"]))
        frame["target_date"] = np.repeat(m["dates"][targets], len(m["merchants"]))
        keep = (m["present"][positions] & m["normal"][targets]).ravel() & ~np.isnan(frame["target"].to_numpy())
        parts.append(frame[keep])
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=FEATURES + ["target"])


def _negative_binomial(mean, dispersion):
    """scipy distribution with the given mean and variance = dispersion x mean."""
    if dispersion <= 1.0:
        return stats.poisson(mean)
    return stats.nbinom(mean / (dispersion - 1.0), 1.0 / dispersion)


def predict(history, base_fit, horizon=HORIZON, amount_ratio=None):
    """Gradient-boosting forecast of the `horizon` days after the last day of `history`.

    base_fit: the Gamma-Poisson fit on the same history (fm.fit). It provides
    the normal-day mask, the holiday factor, the value per transaction, the
    network dispersion and the merchant attributes used by the alerts.
    Returns (merchant_forecast, network_forecast), with the same columns as model.predict.
    """
    m = _matrices(history, base_fit)
    train = _training_rows(m, horizon)
    regressor = HistGradientBoostingRegressor(
        categorical_features=[FEATURES.index(c) for c in CATEGORICAL], **PARAMS)
    regressor.fit(train[FEATURES], train["target"])
    fitted = np.clip(regressor.predict(train[FEATURES]), 1e-6, None)
    dispersion = float(max(1.0, np.mean((train["target"] - fitted) ** 2 / fitted)))

    last = len(m["dates"]) - 1
    rows = fm.forecast_days(base_fit, horizon)
    index = {mid: i for i, mid in enumerate(m["merchants"])}
    means = np.empty(len(rows))
    for h, group in rows.groupby("horizon"):
        target_dow = [group["date"].iloc[0].dayofweek]
        features = _features(m, np.array([last]), h, target_dow)
        predicted = regressor.predict(features[FEATURES])
        means[group.index] = predicted[group["merchant_id"].map(index).to_numpy()]

    rows["normal_level"] = means
    rows["forecast_count"] = means * np.where(rows["is_holiday"], base_fit.holiday_factor, 1.0)
    rows["variance"] = dispersion * rows["forecast_count"]
    dist = _negative_binomial(rows["forecast_count"].to_numpy(), dispersion)
    for name, q in fm.QUANTILES:
        rows[name] = dist.ppf(q)
    rows["forecast_amount"] = rows["forecast_count"] * rows["ticket"]

    net = fm.network_from(rows, base_fit.network_dispersion)
    fm.add_amount_bands(rows, net, amount_ratio)
    return rows, net
