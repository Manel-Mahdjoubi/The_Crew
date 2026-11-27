"""
The five detector statistics (S1-S4 statistical, S5 supplementary elsewhere).

Ported from `backend/detection/v2/detectors.py` (`feature/model-improvements`).
Two changes against that version, both documented where they apply:
the volume tests use the holiday-adjusted expectation (`expected_count`) when
it is present, and the amount test is undefined below MIN_AMOUNT_TRANSACTIONS.

Each detector produces one statistic per merchant-day. Higher means more
unusual. The statistics are deliberately **not** forced onto a common scale:
they are made comparable in calibration.py, by converting each one through its
own alert threshold measured on the calibration region. Pretending that a
negative-binomial tail probability and a robust z-score are the same unit would
be false precision -- a nominal p-value is only as good as the tail model behind
it, and the tail models here differ in quality.

Statistical justification per detector is in the docstring of each function and
summarised in docs/rebuild_evaluation_report.md.

No label column is read anywhere in this module, and no parameter, gate or
threshold refers to a merchant, a category or a date (rule R8).
"""

import numpy as np
import pandas as pd
from scipy import stats
from scipy.special import betaln, gammaln

SUSTAINED_WINDOW = 3     # days, including the current day; see choose-of-window note below
JEFFREYS_PRIOR = 0.5     # Beta(0.5, 0.5) -- the reference prior for a proportion
MIN_LAMBDA = 0.5         # a reference of exactly 0 would make every tail degenerate
#: The amount test compares the day's MEDIAN transaction amount with the
#: merchant's own usual median. On a day with 2-4 transactions that median is
#: one or two heavy-tailed values, not a stable statistic (3 of the rebuild's
#: 10 test-period amount alerts rested on 2-4 transactions), so below this
#: volume the amount test is left undefined rather than guessed at. The volume,
#: decline and interruption tests still assess such a day.
MIN_AMOUNT_TRANSACTIONS = 5

#: The order here is the tie-break order used when two detectors score equally.
DETECTOR_NAMES = ["S1_drop", "S2_surge", "S2_amount", "S3_declined", "S4_interruption"]

#: Which detectors a `low_confidence` row (category reference only) may use.
#: The amount and decline detectors need the merchant's *own* history --- a
#: category-level per-transaction amount or decline rate says almost nothing
#: about an individual merchant --- so they are left undefined rather than
#: guessed at.
LOW_CONFIDENCE_DETECTORS = ["S1_drop", "S2_surge", "S4_interruption"]


def _neg_log10(p):
    """-log10(p), floored so a p of 0 does not become infinite."""
    return -np.log10(np.clip(np.asarray(p, dtype="float64"), 1e-30, 1.0))


def _as_phi(phi, shape):
    """Broadcast a scalar or per-row dispersion to `shape`, never below 1."""
    phi = np.broadcast_to(np.asarray(phi, dtype="float64"), shape).astype("float64")
    return np.where(np.isfinite(phi), np.maximum(phi, 1.0), 1.0)


def _nb_cdf(k, mu, phi):
    """
    P(X <= k) for a count with mean `mu` and variance `phi * mu`.

    phi == 1 is the Poisson case. For phi > 1 this is the negative binomial
    with the same mean and the requested variance, parameterised as
    r = mu / (phi - 1), p = 1 / phi (so that mean = r(1-p)/p = mu and
    variance = mu * phi). `phi` may be a scalar or one value per row, which is
    how a `low_confidence` row gets the wider cross-merchant dispersion.
    """
    k = np.asarray(k, dtype="float64")
    mu = np.asarray(mu, dtype="float64")
    phi = _as_phi(phi, k.shape)
    out = stats.poisson.cdf(k, mu)
    over = phi > 1.0 + 1e-9
    if over.any():
        out = np.asarray(out, dtype="float64").copy()
        out[over] = stats.nbinom.cdf(
            k[over], mu[over] / (phi[over] - 1.0), 1.0 / phi[over])
    return out


def _nb_sf(k, mu, phi):
    """P(X >= k), the upper tail, for the same count model."""
    k = np.asarray(k, dtype="float64")
    mu = np.asarray(mu, dtype="float64")
    phi = _as_phi(phi, k.shape)
    out = stats.poisson.sf(k - 1, mu)
    over = phi > 1.0 + 1e-9
    if over.any():
        out = np.asarray(out, dtype="float64").copy()
        out[over] = stats.nbinom.sf(
            k[over] - 1, mu[over] / (phi[over] - 1.0), 1.0 / phi[over])
    return out


def _beta_binomial_sf(k, n, alpha, beta):
    """
    P(X >= k) under a Beta-Binomial(n, alpha, beta) predictive distribution.

    This is the posterior-predictive tail for "how many of today's n
    transactions would be declined, given what this merchant's past says about
    its decline rate". Using it instead of a plug-in binomial test is the point:
    the historical rate is an *estimate*, and the plug-in test ignores its
    uncertainty. With a Jeffreys prior, a merchant that has had zero declines in
    its whole history gets a small but non-zero rate with wide uncertainty
    instead of an estimated rate of exactly 0 -- which is what made the original
    rank a normal day above all six labelled decline days
    (docs/rebuild_analysis.md section 4.1).

    n here is small (single-digit to low tens), so the sum is computed exactly.
    """
    k = np.asarray(k, dtype="float64")
    n = np.asarray(n, dtype="float64")
    alpha = np.asarray(alpha, dtype="float64")
    beta = np.asarray(beta, dtype="float64")
    out = np.full(k.shape, np.nan)
    ok = (np.isfinite(k) & np.isfinite(n) & (n > 0)
          & np.isfinite(alpha) & np.isfinite(beta) & (alpha > 0) & (beta > 0))
    for i in np.flatnonzero(ok):
        n_i = int(n[i])
        k_i = int(max(k[i], 0))
        if k_i > n_i:
            out[i] = 0.0
            continue
        if k_i <= 0:
            out[i] = 1.0
            continue
        j = np.arange(k_i, n_i + 1, dtype="float64")
        log_terms = (gammaln(n_i + 1) - gammaln(j + 1) - gammaln(n_i - j + 1)
                     + betaln(j + alpha[i], n_i - j + beta[i])
                     - betaln(alpha[i], beta[i]))
        out[i] = float(np.exp(log_terms).sum())
    return out


def compute_detector_statistics(df, dispersion):
    """
    Return a copy of `df` with one column per detector plus the intermediate
    quantities the explanations need.

    `dispersion` is the single global variance-to-mean factor measured on the
    calibration region (references.pooled_dispersion). A sensitivity analysis
    over phi in [1.0, 1.5] left every development recall figure unchanged, so
    this parameter is not a sensitive one -- see the report.
    """
    out = df.copy()
    n_rows = len(out)

    ref = out["ref_count"].to_numpy(dtype="float64")
    lam = np.clip(ref, MIN_LAMBDA, None)

    # Weekday-adjusted expectation, used by the two VOLUME detectors only.
    #
    # The own reference is a trailing median across all seven weekdays, and a
    # residual weekday structure survives that blending (references.
    # weekday_factors documents the measurement: Friday/Saturday run +16.0%
    # against the rest, p = 3.3e-17). S1 and S2_surge compare today's count
    # against that expectation, so both need the weekday-correct value.
    #
    # S2_amount and S3 are untouched because the effect does not exist in their
    # signals: on region A the weekend/weekday difference in log median amount
    # gives p = 0.192 and in decline rate p = 0.429, neither significant. There
    # is nothing there to correct, and correcting anyway would add noise.
    #
    # S4 is also left on the unadjusted reference. A multiplier does change
    # P(X = 0), so this is a deliberate choice rather than a no-op: S4's
    # treatment of irregular and low-volume merchants is the subject of its own
    # separate piece of work, and changing its expectation here would confound
    # the two. Recorded as a known inconsistency -- on a Friday, S1 and S4
    # currently reason from slightly different expected volumes.
    #
    # `expected_count` (reference_levels.apply_holiday_factors) is the weekday
    # expectation times the public-holiday factor, which is exactly 1.0 on every
    # day that is not a cited holiday. It is preferred when present.
    if "expected_count" in out.columns:
        ref_volume = out["expected_count"].to_numpy(dtype="float64")
    elif "ref_count_weekday_adjusted" in out.columns:
        ref_volume = out["ref_count_weekday_adjusted"].to_numpy(dtype="float64")
    else:
        ref_volume = ref
    lam_volume = np.clip(ref_volume, MIN_LAMBDA, None)
    count = out["transaction_count"].to_numpy(dtype="float64")
    has_ref = np.isfinite(ref)

    # A `low_confidence` row is tested against a cross-merchant reference whose
    # spread reflects how much merchants in that category differ in size, not a
    # single merchant's day-to-day noise. Using that wider dispersion is what
    # keeps a brand-new merchant from being flagged for being new.
    phi_row = np.where(
        out["monitoring_state"].to_numpy() == "low_confidence",
        np.clip(out["cat_dispersion"].to_numpy(dtype="float64"), dispersion, None),
        dispersion,
    )

    # ---- S1: lower tail of the count ---------------------------------------
    # Two components, combined with max():
    #
    #  (a) the single day: P(X <= today | reference). This is the statistically
    #      correct test for "today is unusually quiet", and unlike a symmetric
    #      z-score it has no ceiling problem -- a count of 0 against a reference
    #      of 15 is as extreme as the model allows, not merely 57/100
    #      (docs/rebuild_analysis.md section 3.1).
    #
    #  (b) a sustained window: P(sum of the last 3 days <= observed | 3 x
    #      reference). Measured on this data, most individual drop days are not
    #      statistically remarkable -- the 11 labelled drop days have a median
    #      single-day statistic of 1.67 against a normal-day maximum of 3.44 --
    #      but a run of mildly quiet days is. Window lengths 3, 4 and 5 all
    #      recover 8/11 and 7 recovers 7/11, so the choice sits on a flat
    #      plateau rather than a knife edge; 3 is chosen as the shortest member
    #      of that plateau, i.e. the least detection delay. It was not chosen
    #      for recovering the known episodes.
    #
    # The sustained component is gated on the current day still being below the
    # reference. Without that gate it fires on the day activity *returns*: the
    # day after a six-day interruption has a 3-day sum of 18 against an expected
    # 39, the third-largest sustained statistic in the whole calibration region,
    # and it is a recovery, not an ongoing drop.
    # The rolling sum must see each merchant's days in chronological order.
    # `groupby(...).transform(rolling)` consumes each group's rows in the order
    # they appear in the frame, so until this was fixed the result depended on
    # the caller's row order. It was correct only because the merchant-day CSVs
    # happen to be written date-ascending (backend/data/prepare_data.py).
    # Grouping by date instead of merchant is in fact still safe -- each
    # merchant's rows stay ascending within it -- but any descending or shuffled
    # frame produced silently wrong sums, with nothing to signal it.
    #
    # Sorting positionally and scattering the result back keeps this independent
    # of both the caller's row order and the frame's index, and leaves the
    # returned frame in exactly the order it was given. `date` is a
    # zero-padded YYYY-MM-DD string, so a lexicographic sort is chronological.
    # In np.lexsort the last key is primary: merchant first, then date.
    chronological = np.lexsort((out["date"].to_numpy(), out["merchant_id"].to_numpy()))
    window_sum_sorted = (
        pd.Series(count[chronological])
        .groupby(pd.Series(out["merchant_id"].to_numpy()[chronological]), sort=False)
        .transform(lambda s: s.rolling(SUSTAINED_WINDOW, min_periods=SUSTAINED_WINDOW).sum())
        .to_numpy(dtype="float64")
    )
    window_sum = np.empty(n_rows, dtype="float64")
    window_sum[chronological] = window_sum_sorted

    single_drop = np.where(has_ref, _neg_log10(_nb_cdf(count, lam_volume, phi_row)), np.nan)
    sustained = np.where(
        has_ref & np.isfinite(window_sum),
        _neg_log10(_nb_cdf(window_sum, SUSTAINED_WINDOW * lam_volume, phi_row)),
        np.nan,
    )
    # The recovery gate uses the same expectation the statistic does, so a day
    # cannot be called "still depressed" against one reference and scored
    # against another.
    still_depressed = count < ref_volume
    sustained_gated = np.where(still_depressed, np.nan_to_num(sustained, nan=0.0), 0.0)
    out["S1_drop"] = np.where(has_ref,
                              np.fmax(np.nan_to_num(single_drop, nan=0.0), sustained_gated),
                              np.nan)
    out["s1_single_day_stat"] = single_drop
    out["s1_sustained_stat"] = np.where(has_ref, sustained_gated, np.nan)
    out["s1_window_sum"] = window_sum

    # ---- S2 (volume side): upper tail of the count --------------------------
    out["S2_surge"] = np.where(has_ref, _neg_log10(_nb_sf(count, lam_volume, phi_row)), np.nan)

    # ---- S2 (amount side): robust shift in per-transaction amount -----------
    # A robust z-score of log(median_amount) against the merchant's own trailing
    # median and MAD. This is reported as a z, not as a p-value: the residual is
    # not Gaussian enough for a normal tail to mean anything, so it is calibrated
    # empirically in calibration.py instead of being dressed up as a probability.
    log_amount = out["log_median_amount"].to_numpy(dtype="float64")
    amount_ref = out["own_ref_log_amount"].to_numpy(dtype="float64")
    amount_sigma = out["own_ref_log_amount_sigma"].to_numpy(dtype="float64")
    amount_z = (log_amount - amount_ref) / amount_sigma
    out["s2_amount_z"] = amount_z
    enough_for_amount = count >= MIN_AMOUNT_TRANSACTIONS
    out["S2_amount"] = np.where(np.isfinite(amount_z) & enough_for_amount,
                                np.clip(amount_z, 0.0, None), np.nan)

    # ---- S3: upper tail of the declined count, denominator-aware ------------
    # The denominator is today's own transaction_count, so a merchant with 3
    # transactions and 1 decline is not treated like one with 30 and 10. No
    # minimum-volume gate is needed: the Beta-Binomial tail is naturally
    # unimpressed by a single decline out of two attempts.
    past_declined = out["own_past_declined_total"].to_numpy(dtype="float64")
    past_total = out["own_past_tx_total"].to_numpy(dtype="float64")
    declined = out["declined_count"].to_numpy(dtype="float64")
    alpha = past_declined + JEFFREYS_PRIOR
    beta = np.maximum(past_total - past_declined, 0.0) + JEFFREYS_PRIOR
    s3_tail = _beta_binomial_sf(declined, count, alpha, beta)
    out["S3_declined"] = np.where(np.isfinite(past_total) & (count > 0),
                                  _neg_log10(s3_tail), np.nan)

    # ---- S4: complete interruption -----------------------------------------
    # P(X = 0 | reference) for a merchant that is normally active. For a Poisson
    # this is exp(-lambda), so the statistic is 0.4343 * lambda: it rises with
    # how busy the merchant normally is and is automatically small for a tiny
    # merchant. That replaces the original's ad-hoc `50 + 5 x reference` and
    # removes the need for a minimum-activity gate -- a merchant that normally
    # does 2 transactions a day simply cannot reach the threshold by going
    # quiet for a day, which is the desired behaviour.
    #
    # S4 stays on the weekday-UNadjusted reference (the rebuild's documented
    # choice), but it does take the public-holiday factor: a merchant that is
    # closed on a cited holiday is far less surprising than one closed on an
    # ordinary day. This is the measured counterpart of the original detector's
    # fixed halving of the interruption score on a holiday.
    if "holiday_factor" in out.columns:
        holiday = out["holiday_factor"].to_numpy(dtype="float64")
        lam_interruption = np.clip(ref * np.where(np.isfinite(holiday), holiday, 1.0),
                                   MIN_LAMBDA, None)
    else:
        lam_interruption = lam
    zero_day = out["has_activity"].to_numpy() == 0
    out["S4_interruption"] = np.where(
        has_ref,
        np.where(zero_day, _neg_log10(_nb_cdf(np.zeros(n_rows), lam_interruption, phi_row)), 0.0),
        np.nan,
    )

    # Detectors a low_confidence row is not allowed to use.
    low_conf = out["monitoring_state"].to_numpy() == "low_confidence"
    for name in DETECTOR_NAMES:
        if name not in LOW_CONFIDENCE_DETECTORS:
            out.loc[low_conf, name] = np.nan
    # A not_monitored row has no reference at all: every detector is undefined.
    not_monitored = out["monitoring_state"].to_numpy() == "not_monitored"
    for name in DETECTOR_NAMES:
        out.loc[not_monitored, name] = np.nan

    return out
