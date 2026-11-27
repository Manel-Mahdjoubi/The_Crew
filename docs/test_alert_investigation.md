# Test-alert investigation - the 69 test-period alerts

**Audited commit:** `a8b95b3`. Source: `outputs/v2/anomalies.csv` (test split) plus a
read-only re-run of `predict.prepare()`. No prediction was modified and no alert was
relabelled.

> ## These 69 alerts are UNLABELLED PREDICTIONS
> The test period 2026-10-25 to 2026-11-13 carries **no ground truth of any kind**.
> Nothing in this document classifies an alert as a true or a false positive, and no
> count here is a performance measurement. Where behavioural evidence points strongly
> toward an explanation, it is stated as an inference and labelled as one.

No card identifier appears anywhere below; the detector never has access to one.

---

## 1. Summary

| | |
|---|---|
| Alerts | **69** of 711 test merchant-days (9.7%) |
| Merchants alerting | 28 of 36 |
| Merchant-level episodes (consecutive days) | 43 |
| Criticality | high: 44, critical: 25 |
| Reported types | SPIKE_DECLINED: 23, DROP_VOLUME: 16, INTERRUPTION: 11, SPIKE_AMOUNT: 10, ATYPICAL_SURGE: 9 |
| Monitoring state | monitored: 69 |
| Alerts from `low_confidence` or thin history | **0** |
| Alerts on the unseen merchant MER-6060 | **0** (of its 11 rows) |
| Isolation Forest corroborates (tail ratio > 1) | 5 of 69 |

Two calendar dates carry 24 of the 69 alerts:

| Date | Alerts | Character |
|---|---|---|
| 2026-11-05 | 15 | network-wide decline event, all 7 categories |
| 2026-11-01 | 9 | fixed-date Algerian national holiday, network volume 60% of median |
| the other 18 days | 45 | merchant-level |

---

## 2. All 69 alerts

`Ref` is the merchant's own trailing 28-day median transaction count. `Decl` is
declined transactions that day. `Median amt` is the day's median transaction amount.
`IF` is the Isolation Forest tail ratio; above 1 means beyond its calibration tail.

| # | Merchant | Date | Day | Category | Score | Rule | Reported type | Crit. | State | Tx | Ref | Decl | Median amt | IF |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | MER-1247 | 2026-10-25 | Sun | Electronics & Tech | 97.50 | S2 | SPIKE_AMOUNT | high | monitored | 4 | 10.0 | 0 | 136,165 | 0.98 |
| 2 | MER-3470 | 2026-10-25 | Sun | Retail & Apparel | 95.53 | S3 | SPIKE_DECLINED | high | monitored | 7 | 10.0 | 3 | 8,652 | 0.86 |
| 3 | MER-7175 | 2026-10-25 | Sun | Food & Dining | 99.48 | S4 | INTERRUPTION | critical | monitored | 0 | 20.0 | 0 | n/a | 0.66 |
| 4 | MER-1247 | 2026-10-26 | Mon | Electronics & Tech | 98.54 | S2 | SPIKE_AMOUNT | critical | monitored | 2 | 10.0 | 0 | 222,866 | 0.87 |
| 5 | MER-3470 | 2026-10-26 | Mon | Retail & Apparel | 98.50 | S3 | SPIKE_DECLINED | critical | monitored | 11 | 10.0 | 6 | 6,747 | 0.95 |
| 6 | MER-5199 | 2026-10-26 | Mon | Digital Services & Telecom | 95.30 | S3 | SPIKE_DECLINED | high | monitored | 20 | 16.0 | 3 | 2,550 | 0.70 |
| 7 | MER-7175 | 2026-10-26 | Mon | Food & Dining | 99.48 | S4 | INTERRUPTION | critical | monitored | 0 | 20.0 | 0 | n/a | 0.66 |
| 8 | MER-7916 | 2026-10-26 | Mon | Food & Dining | 99.90 | S2 | ATYPICAL_SURGE | critical | monitored | 49 | 14.0 | 1 | 3,005 | 1.05 |
| 9 | MER-8410 | 2026-10-26 | Mon | Digital Services & Telecom | 95.42 | S1 | DROP_VOLUME | high | monitored | 2 | 11.0 | 0 | 3,009 | 0.99 |
| 10 | MER-1247 | 2026-10-27 | Tue | Electronics & Tech | 97.55 | S1 | DROP_VOLUME | high | monitored | 4 | 10.0 | 0 | 73,492 | 0.96 |
| 11 | MER-3470 | 2026-10-27 | Tue | Retail & Apparel | 98.35 | S3 | SPIKE_DECLINED | critical | monitored | 10 | 10.0 | 6 | 8,531 | 0.95 |
| 12 | MER-4211 | 2026-10-27 | Tue | Food & Dining | 95.31 | S3 | SPIKE_DECLINED | high | monitored | 15 | 9.0 | 3 | 2,892 | 0.96 |
| 13 | MER-5693 | 2026-10-27 | Tue | Food & Dining | 95.64 | S3 | SPIKE_DECLINED | high | monitored | 16 | 11.5 | 2 | 2,732 | 0.68 |
| 14 | MER-7175 | 2026-10-27 | Tue | Food & Dining | 100.00 | S4 | INTERRUPTION | critical | monitored | 0 | 19.5 | 0 | n/a | 0.66 |
| 15 | MER-7916 | 2026-10-27 | Tue | Food & Dining | 99.44 | S2 | ATYPICAL_SURGE | critical | monitored | 40 | 14.0 | 1 | 3,594 | 1.03 |
| 16 | MER-8410 | 2026-10-27 | Tue | Digital Services & Telecom | 98.89 | S1 | DROP_VOLUME | critical | monitored | 2 | 10.5 | 0 | 1,860 | 0.77 |
| 17 | MER-1247 | 2026-10-28 | Wed | Electronics & Tech | 95.20 | S2 | SPIKE_AMOUNT | high | monitored | 10 | 10.0 | 0 | 90,594 | 0.69 |
| 18 | MER-3470 | 2026-10-28 | Wed | Retail & Apparel | 98.39 | S3 | SPIKE_DECLINED | critical | monitored | 6 | 10.0 | 5 | 9,921 | 0.89 |
| 19 | MER-7175 | 2026-10-28 | Wed | Food & Dining | 100.00 | S4 | INTERRUPTION | critical | monitored | 0 | 19.5 | 0 | n/a | 0.66 |
| 20 | MER-7916 | 2026-10-28 | Wed | Food & Dining | 99.93 | S2 | ATYPICAL_SURGE | critical | monitored | 51 | 14.0 | 1 | 3,010 | 1.03 |
| 21 | MER-8410 | 2026-10-28 | Wed | Digital Services & Telecom | 99.20 | S1 | DROP_VOLUME | critical | monitored | 1 | 10.0 | 0 | 2,841 | 0.77 |
| 22 | MER-7175 | 2026-10-29 | Thu | Food & Dining | 100.00 | S4 | INTERRUPTION | critical | monitored | 0 | 19.5 | 0 | n/a | 0.66 |
| 23 | MER-7916 | 2026-10-29 | Thu | Food & Dining | 99.96 | S2 | ATYPICAL_SURGE | critical | monitored | 54 | 14.0 | 2 | 3,082 | 0.97 |
| 24 | MER-8410 | 2026-10-29 | Thu | Digital Services & Telecom | 99.27 | S1 | DROP_VOLUME | critical | monitored | 1 | 9.5 | 0 | 1,560 | 0.82 |
| 25 | MER-3964 | 2026-10-30 | Fri | Electronics & Tech | 95.12 | S2 | ATYPICAL_SURGE | high | monitored | 24 | 13.0 | 0 | 21,149 | 0.75 |
| 26 | MER-5446 | 2026-10-31 | Sat | Retail & Apparel | 95.92 | S2 | ATYPICAL_SURGE | high | monitored | 31 | 17.0 | 1 | 7,787 | 0.79 |
| 27 | MER-1247 | 2026-11-01 | Sun | Electronics & Tech | 96.05 | S1 | DROP_VOLUME | high | monitored | 1 | 10.0 | 0 | 17,946 | 0.87 |
| 28 | MER-1494 | 2026-11-01 | Sun | Retail & Apparel | 97.37 | S1 | DROP_VOLUME | high | monitored | 2 | 15.0 | 0 | 7,907 | 0.76 |
| 29 | MER-2235 | 2026-11-01 | Sun | Electronics & Tech | 95.42 | S1 | DROP_VOLUME | high | monitored | 2 | 11.0 | 1 | 26,277 | 0.95 |
| 30 | MER-3470 | 2026-11-01 | Sun | Retail & Apparel | 97.35 | S4 | INTERRUPTION | high | monitored | 0 | 10.0 | 0 | n/a | 0.66 |
| 31 | MER-4458 | 2026-11-01 | Sun | Groceries & Supermarkets | 96.08 | S2 | SPIKE_AMOUNT | high | monitored | 3 | 9.0 | 0 | 13,522 | 0.85 |
| 32 | MER-4952 | 2026-11-01 | Sun | Electronics & Tech | 96.97 | S1 | DROP_VOLUME | high | monitored | 2 | 14.0 | 0 | 20,301 | 0.68 |
| 33 | MER-5446 | 2026-11-01 | Sun | Retail & Apparel | 97.34 | S1 | DROP_VOLUME | high | monitored | 3 | 17.0 | 0 | 11,401 | 0.74 |
| 34 | MER-6434 | 2026-11-01 | Sun | Retail & Apparel | 96.60 | S1 | DROP_VOLUME | high | monitored | 4 | 17.0 | 0 | 17,988 | 1.06 |
| 35 | MER-9398 | 2026-11-01 | Sun | Food & Dining | 96.38 | S3 | SPIKE_DECLINED | high | monitored | 12 | 11.0 | 3 | 2,563 | 0.90 |
| 36 | MER-2729 | 2026-11-02 | Mon | Groceries & Supermarkets | 99.08 | S4 | INTERRUPTION | critical | monitored | 0 | 16.5 | 0 | n/a | 0.66 |
| 37 | MER-2729 | 2026-11-03 | Tue | Groceries & Supermarkets | 99.42 | S4 | INTERRUPTION | critical | monitored | 0 | 16.5 | 0 | n/a | 0.66 |
| 38 | MER-4705 | 2026-11-03 | Tue | Retail & Apparel | 95.93 | S2 | SPIKE_AMOUNT | high | monitored | 5 | 12.0 | 0 | 21,277 | 0.75 |
| 39 | MER-5446 | 2026-11-03 | Tue | Retail & Apparel | 95.85 | S1 | DROP_VOLUME | high | monitored | 14 | 17.0 | 0 | 16,000 | 0.63 |
| 40 | MER-2729 | 2026-11-04 | Wed | Groceries & Supermarkets | 99.99 | S4 | INTERRUPTION | critical | monitored | 0 | 15.5 | 0 | n/a | 0.66 |
| 41 | MER-7422 | 2026-11-04 | Wed | Travel & Hospitality | 96.25 | S2 | SPIKE_AMOUNT | high | monitored | 15 | 14.0 | 1 | 58,863 | 0.79 |
| 42 | MER-1741 | 2026-11-05 | Thu | Groceries & Supermarkets | 98.48 | S3 | SPIKE_DECLINED | critical | monitored | 20 | 19.0 | 6 | 6,036 | 0.92 |
| 43 | MER-2729 | 2026-11-05 | Thu | Groceries & Supermarkets | 99.45 | S1 | DROP_VOLUME | critical | monitored | 12 | 15.5 | 4 | 4,993 | 0.85 |
| 44 | MER-2976 | 2026-11-05 | Thu | Healthcare & Pharmacy | 96.53 | S3 | SPIKE_DECLINED | high | monitored | 11 | 11.0 | 3 | 5,498 | 0.85 |
| 45 | MER-3964 | 2026-11-05 | Thu | Electronics & Tech | 98.77 | S3 | SPIKE_DECLINED | critical | monitored | 16 | 14.5 | 4 | 25,255 | 0.91 |
| 46 | MER-4458 | 2026-11-05 | Thu | Groceries & Supermarkets | 97.74 | S3 | SPIKE_DECLINED | high | monitored | 6 | 8.0 | 3 | 8,180 | 0.87 |
| 47 | MER-5446 | 2026-11-05 | Thu | Retail & Apparel | 97.36 | S3 | SPIKE_DECLINED | high | monitored | 11 | 15.0 | 3 | 7,332 | 0.87 |
| 48 | MER-5693 | 2026-11-05 | Thu | Food & Dining | 95.98 | S3 | SPIKE_DECLINED | high | monitored | 8 | 11.0 | 2 | 3,337 | 0.91 |
| 49 | MER-6434 | 2026-11-05 | Thu | Retail & Apparel | 95.05 | S1 | DROP_VOLUME | high | monitored | 9 | 17.0 | 0 | 10,589 | 0.72 |
| 50 | MER-6681 | 2026-11-05 | Thu | Electronics & Tech | 97.79 | S3 | SPIKE_DECLINED | high | monitored | 10 | 9.0 | 2 | 13,821 | 0.85 |
| 51 | MER-7422 | 2026-11-05 | Thu | Travel & Hospitality | 96.34 | S3 | SPIKE_DECLINED | high | monitored | 18 | 14.0 | 4 | 30,135 | 0.81 |
| 52 | MER-7669 | 2026-11-05 | Thu | Food & Dining | 97.31 | S3 | SPIKE_DECLINED | high | monitored | 12 | 12.0 | 4 | 2,963 | 0.85 |
| 53 | MER-7916 | 2026-11-05 | Thu | Food & Dining | 96.39 | S3 | SPIKE_DECLINED | high | monitored | 11 | 14.5 | 3 | 3,354 | 0.94 |
| 54 | MER-8163 | 2026-11-05 | Thu | Digital Services & Telecom | 97.19 | S3 | SPIKE_DECLINED | high | monitored | 24 | 13.0 | 3 | 2,348 | 0.91 |
| 55 | MER-8904 | 2026-11-05 | Thu | Digital Services & Telecom | 97.57 | S3 | SPIKE_DECLINED | high | monitored | 14 | 17.5 | 4 | 2,140 | 0.92 |
| 56 | MER-9398 | 2026-11-05 | Thu | Food & Dining | 96.75 | S3 | SPIKE_DECLINED | high | monitored | 8 | 13.0 | 3 | 2,581 | 0.89 |
| 57 | MER-2729 | 2026-11-06 | Fri | Groceries & Supermarkets | 96.07 | S1 | DROP_VOLUME | high | monitored | 13 | 15.5 | 0 | 5,439 | 0.68 |
| 58 | MER-3964 | 2026-11-06 | Fri | Electronics & Tech | 97.00 | S2 | ATYPICAL_SURGE | high | monitored | 30 | 14.5 | 0 | 25,607 | 0.72 |
| 59 | MER-1000 | 2026-11-07 | Sat | Electronics & Tech | 95.58 | S2 | ATYPICAL_SURGE | high | monitored | 22 | 11.0 | 1 | 20,999 | 0.83 |
| 60 | MER-4705 | 2026-11-09 | Mon | Retail & Apparel | 95.12 | S3 | SPIKE_DECLINED | high | monitored | 11 | 11.0 | 2 | 11,284 | 0.75 |
| 61 | MER-5693 | 2026-11-09 | Mon | Food & Dining | 95.26 | S2 | SPIKE_AMOUNT | high | monitored | 14 | 11.0 | 0 | 4,261 | 0.71 |
| 62 | MER-8657 | 2026-11-09 | Mon | Travel & Hospitality | 96.26 | S2 | SPIKE_AMOUNT | high | monitored | 25 | 19.0 | 1 | 102,975 | 0.73 |
| 63 | MER-5940 | 2026-11-10 | Tue | Retail & Apparel | 95.89 | S2 | ATYPICAL_SURGE | high | monitored | 24 | 12.0 | 0 | 7,553 | 0.83 |
| 64 | MER-8657 | 2026-11-10 | Tue | Travel & Hospitality | 95.87 | S2 | SPIKE_AMOUNT | high | monitored | 16 | 19.5 | 0 | 99,370 | 0.84 |
| 65 | MER-4211 | 2026-11-11 | Wed | Food & Dining | 95.85 | S2 | SPIKE_AMOUNT | high | monitored | 7 | 11.0 | 0 | 4,996 | 0.70 |
| 66 | MER-6434 | 2026-11-11 | Wed | Retail & Apparel | 97.23 | S1 | DROP_VOLUME | high | monitored | 4 | 16.5 | 0 | 22,009 | 0.86 |
| 67 | MER-1494 | 2026-11-12 | Thu | Retail & Apparel | 98.28 | S3 | SPIKE_DECLINED | critical | monitored | 10 | 15.5 | 5 | 18,316 | 1.02 |
| 68 | MER-6434 | 2026-11-12 | Thu | Retail & Apparel | 99.48 | S4 | INTERRUPTION | critical | monitored | 0 | 15.0 | 0 | n/a | 0.66 |
| 69 | MER-6434 | 2026-11-13 | Fri | Retail & Apparel | 99.90 | S4 | INTERRUPTION | critical | monitored | 0 | 14.0 | 0 | n/a | 0.66 |

---

## 3. Group 1 - the network-wide decline event of 2026-11-05

**15 alerts, 15 distinct merchants, 7 of 7 categories.** Types: SPIKE_DECLINED x 13, DROP_VOLUME x 2.

| Merchant | Category | Tx | Declined | Share | Ref | Score | Type |
|---|---|---|---|---|---|---|---|
| MER-1741 | Groceries & Supermarkets | 20 | 6 | 30.0% | 19.0 | 98.48 | SPIKE_DECLINED |
| MER-2729 | Groceries & Supermarkets | 12 | 4 | 33.3% | 15.5 | 99.45 | DROP_VOLUME |
| MER-2976 | Healthcare & Pharmacy | 11 | 3 | 27.3% | 11.0 | 96.53 | SPIKE_DECLINED |
| MER-3964 | Electronics & Tech | 16 | 4 | 25.0% | 14.5 | 98.77 | SPIKE_DECLINED |
| MER-4458 | Groceries & Supermarkets | 6 | 3 | 50.0% | 8.0 | 97.74 | SPIKE_DECLINED |
| MER-5446 | Retail & Apparel | 11 | 3 | 27.3% | 15.0 | 97.36 | SPIKE_DECLINED |
| MER-5693 | Food & Dining | 8 | 2 | 25.0% | 11.0 | 95.98 | SPIKE_DECLINED |
| MER-6434 | Retail & Apparel | 9 | 0 | 0.0% | 17.0 | 95.05 | DROP_VOLUME |
| MER-6681 | Electronics & Tech | 10 | 2 | 20.0% | 9.0 | 97.79 | SPIKE_DECLINED |
| MER-7422 | Travel & Hospitality | 18 | 4 | 22.2% | 14.0 | 96.34 | SPIKE_DECLINED |
| MER-7669 | Food & Dining | 12 | 4 | 33.3% | 12.0 | 97.31 | SPIKE_DECLINED |
| MER-7916 | Food & Dining | 11 | 3 | 27.3% | 14.5 | 96.39 | SPIKE_DECLINED |
| MER-8163 | Digital Services & Telecom | 24 | 3 | 12.5% | 13.0 | 97.19 | SPIKE_DECLINED |
| MER-8904 | Digital Services & Telecom | 14 | 4 | 28.6% | 17.5 | 97.57 | SPIKE_DECLINED |
| MER-9398 | Food & Dining | 8 | 3 | 37.5% | 13.0 | 96.75 | SPIKE_DECLINED |

Network context for that day, against the calibration period:

| | 2026-11-05 | Region A average | Region A maximum |
|---|---|---|---|
| Network decline rate | **0.1610** | 0.0267 | 0.0496 |
| Median merchant rejection rate | **14.4%** | 0.0% | - |
| Network transaction volume | 441 (1.00x test median) | - | - |

**Inference, not a measurement.** Thirteen simultaneous decline spikes spanning every
merchant category, with a six-fold elevation in the network decline rate on a day of
otherwise completely normal transaction volume, is the signature of one shared cause -
an authorization, gateway or issuer-side problem - rather than fifteen independent
merchant incidents. This cannot be confirmed without operational records.

**Caution against over-reading.** Simultaneity is evidence of a shared cause, not proof.
Two of the fifteen are not decline alerts at all: MER-2729 is on day 4 of its own
volume collapse, and MER-6434 is inside a separate multi-day drop. Those two are
plausibly unrelated and should not be folded into the event.

**Episode-counting consequence.** The detector emits these as 15 independent alerts with
no grouping of any kind. An operator queue built directly on this output would open 15
incidents for what is most likely one.

---

## 4. Group 2 - the public holiday of 2026-11-01

**9 alerts, 9 merchants, 4 categories.** 1 November is the Anniversary
of the Revolution, a fixed-Gregorian Algerian national holiday. The detector has **no
holiday and no weekday term**, so it cannot treat the date as context.

| Merchant | Category | Tx | Ref | Score | Type |
|---|---|---|---|---|---|
| MER-1247 | Electronics & Tech | 1 | 10.0 | 96.05 | DROP_VOLUME |
| MER-1494 | Retail & Apparel | 2 | 15.0 | 97.37 | DROP_VOLUME |
| MER-2235 | Electronics & Tech | 2 | 11.0 | 95.42 | DROP_VOLUME |
| MER-3470 | Retail & Apparel | 0 | 10.0 | 97.35 | INTERRUPTION |
| MER-4458 | Groceries & Supermarkets | 3 | 9.0 | 96.08 | SPIKE_AMOUNT |
| MER-4952 | Electronics & Tech | 2 | 14.0 | 96.97 | DROP_VOLUME |
| MER-5446 | Retail & Apparel | 3 | 17.0 | 97.34 | DROP_VOLUME |
| MER-6434 | Retail & Apparel | 4 | 17.0 | 96.60 | DROP_VOLUME |
| MER-9398 | Food & Dining | 12 | 11.0 | 96.38 | SPIKE_DECLINED |

Network volume that day was **266 transactions against a test-period median of 441** -
60% of normal, the lowest of all 20 test days by a wide margin, the next lowest being
0.87x. Six of the nine alerts are DROP_VOLUME and one is an INTERRUPTION.

**Inference, not a measurement.** A network-wide 40% volume reduction on a known public
holiday is expected behaviour for a payment network. These nine are far more likely to
be holiday trading patterns than nine simultaneous merchant incidents.

Note how this compounds with the S2_amount weakness recorded in
`final_model_audit.md` section 3: MER-4458 (3 transactions) and MER-6434 (4
transactions) raise alerts whose statistics rest on the median of three and four
heavy-tailed amounts. Low-volume days are exactly what a holiday produces.

---

## 5. Group 3 - the 11 zero-activity days

All 11 zero-activity test days are alerted, across 4 merchants. Every one is
reported as INTERRUPTION under signal S4.

| Merchant | Date | Day | Ref | Score | Part of |
|---|---|---|---|---|---|
| MER-2729 | 2026-11-02 | Mon | 16.5 | 99.08 | 3 consecutive, 2026-11-02 to 11-04 |
| MER-2729 | 2026-11-03 | Tue | 16.5 | 99.42 | 3 consecutive, 2026-11-02 to 11-04 |
| MER-2729 | 2026-11-04 | Wed | 15.5 | 99.99 | 3 consecutive, 2026-11-02 to 11-04 |
| MER-3470 | 2026-11-01 | Sun | 10.0 | 97.35 | 1 day, on the public holiday |
| MER-6434 | 2026-11-12 | Thu | 15.0 | 99.48 | 2 consecutive, 2026-11-12 to 11-13 |
| MER-6434 | 2026-11-13 | Fri | 14.0 | 99.90 | 2 consecutive, 2026-11-12 to 11-13 |
| MER-7175 | 2026-10-25 | Sun | 20.0 | 99.48 | 5 consecutive, 2026-10-25 to 10-29 |
| MER-7175 | 2026-10-26 | Mon | 20.0 | 99.48 | 5 consecutive, 2026-10-25 to 10-29 |
| MER-7175 | 2026-10-27 | Tue | 19.5 | 100.00 | 5 consecutive, 2026-10-25 to 10-29 |
| MER-7175 | 2026-10-28 | Wed | 19.5 | 100.00 | 5 consecutive, 2026-10-25 to 10-29 |
| MER-7175 | 2026-10-29 | Thu | 19.5 | 100.00 | 5 consecutive, 2026-10-25 to 10-29 |

**S4 is the one detector with no calibrated false-alert rate.** Region A contains zero
zero-activity days, so no empirical quantile exists and the threshold is a *declared*
p = 1e-3. These 11 days are all judged by an uncalibrated rule.

**Behavioural reading, strongest evidence first.**

- **MER-7175, 5 consecutive days from the very first test day**, reference 20/day. A
  well-established merchant going completely silent for five days is the clearest
  candidate for a genuine technical interruption in the whole test period. Its recovery
  day, 2026-10-30 with 24 transactions, correctly raises nothing: the recovery gate
  works as designed.
- **MER-2729, 3 consecutive days**, reference 16.5, followed by two depressed days (12
  and 13) that are themselves alerted as DROP_VOLUME - a five-day episode in total.
- **MER-6434, the final two days of the test period**, reference 15 then 14. Note that
  this reference has itself eroded from 17 across the period, which is the baseline
  contamination effect quantified in `final_model_audit.md` section 2.
- **MER-3470, a single day, on the public holiday.** The weakest of the four: a one-day
  closure on a national holiday is the expected pattern, and the detector has no
  calendar context to apply.

None of this is verifiable here. A planned closure, a stocktake and a terminal outage
are indistinguishable in this data.

---

## 6. Group 4 - repeated alerts from the same merchant

17 of 28 alerting merchants account for 58 of the 69 alerts.

| Merchant | Alerts | Dates |
|---|---|---|
| MER-1247 | 5 | 2026-10-25, 2026-10-26, 2026-10-27, 2026-10-28, 2026-11-01 |
| MER-2729 | 5 | 2026-11-02, 2026-11-03, 2026-11-04, 2026-11-05, 2026-11-06 |
| MER-3470 | 5 | 2026-10-25, 2026-10-26, 2026-10-27, 2026-10-28, 2026-11-01 |
| MER-7175 | 5 | 2026-10-25, 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29 |
| MER-6434 | 5 | 2026-11-01, 2026-11-05, 2026-11-11, 2026-11-12, 2026-11-13 |
| MER-7916 | 5 | 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29, 2026-11-05 |
| MER-5446 | 4 | 2026-10-31, 2026-11-01, 2026-11-03, 2026-11-05 |
| MER-8410 | 4 | 2026-10-26, 2026-10-27, 2026-10-28, 2026-10-29 |
| MER-5693 | 3 | 2026-10-27, 2026-11-05, 2026-11-09 |
| MER-3964 | 3 | 2026-10-30, 2026-11-05, 2026-11-06 |
| MER-4458 | 2 | 2026-11-01, 2026-11-05 |
| MER-4705 | 2 | 2026-11-03, 2026-11-09 |
| MER-9398 | 2 | 2026-11-01, 2026-11-05 |
| MER-1494 | 2 | 2026-11-01, 2026-11-12 |
| MER-7422 | 2 | 2026-11-04, 2026-11-05 |
| MER-8657 | 2 | 2026-11-09, 2026-11-10 |
| MER-4211 | 2 | 2026-10-27, 2026-11-11 |

Repetition has two quite different causes here and the output does not distinguish
them: a genuinely sustained merchant episode (MER-7175's five silent days, MER-2729's
five-day collapse) against a merchant appearing once in each of several unrelated
groups. MER-6434 is the clearest example of the latter - it alerts on the holiday, on
the network decline day, and in its own end-of-period drop. Three separate causes,
five alerts, one merchant.

---

## 7. Group 5 - weak historical references and newly onboarded merchants

**Zero alerts in either category.**

| Check | Result |
|---|---|
| Alerts where `monitoring_state != monitored` | **0** |
| Alerts where `history_days < 14` | **0** |
| Alerts on MER-6060, first seen 2026-11-03, unseen in training | **0** of 11 rows |
| Test rows in `low_confidence` | 7 (MER-6060's first 7 days) |
| Test rows in `not_monitored` | 0 |

MER-6060 in full:

| Date | State | Tx | Reference | Score |
|---|---|---|---|---|
| 2026-11-03 | low_confidence | 3 | 11.0 | 71.01 |
| 2026-11-04 | low_confidence | 8 | 11.0 | 21.02 |
| 2026-11-05 | low_confidence | 5 | 11.0 | 92.60 |
| 2026-11-06 | low_confidence | 9 | 11.0 | 47.61 |
| 2026-11-07 | low_confidence | 8 | 11.0 | 47.99 |
| 2026-11-08 | low_confidence | 13 | 11.0 | 22.16 |
| 2026-11-09 | low_confidence | 7 | 11.0 | 27.42 |
| 2026-11-10 | monitored | 6 | 8.0 | 18.50 |
| 2026-11-11 | monitored | 8 | 7.5 | 15.06 |
| 2026-11-12 | monitored | 8 | 8.0 | 12.42 |
| 2026-11-13 | monitored | 6 | 8.0 | 18.50 |

Scores run 12.4 to 92.6, all below the alert boundary of 95. Its first 7 days are
`low_confidence` - judged against a category reference and barred from alerting by
design - and from 2026-11-10 it has 7 days of its own history and becomes `monitored`.

This is the intended behaviour and it works. The cost is recorded in
`final_model_audit.md`: a genuine interruption at a merchant in its first week would
raise nothing at all.

---

## 8. Group 6 - amount and decline behaviour

**SPIKE_AMOUNT: 10 alerts.** Of these, 3 sit on a day with four or fewer
transactions, where the day's median amount is computed from at most four heavy-tailed
values - per-transaction skew is 4.84 and excess kurtosis 52.2.

| Merchant | Date | Tx | Median amt | Score |
|---|---|---|---|---|
| MER-1247 | 2026-10-26 | 2 | 222,866 | 98.54 |
| MER-4458 | 2026-11-01 | 3 | 13,522 | 96.08 |
| MER-1247 | 2026-10-25 | 4 | 136,165 | 97.50 |
| MER-4705 | 2026-11-03 | 5 | 21,277 | 95.93 |
| MER-4211 | 2026-11-11 | 7 | 4,996 | 95.85 |
| MER-1247 | 2026-10-28 | 10 | 90,594 | 95.20 |
| MER-5693 | 2026-11-09 | 14 | 4,261 | 95.26 |
| MER-7422 | 2026-11-04 | 15 | 58,863 | 96.25 |
| MER-8657 | 2026-11-10 | 16 | 99,370 | 95.87 |
| MER-8657 | 2026-11-09 | 25 | 102,975 | 96.26 |

**SPIKE_DECLINED: 23 alerts**, of which 13 fall on 2026-11-05 alone. The minimum
transaction count among them is 6, so none rests on a tiny denominator: the
Beta-Binomial denominator handling is doing its job.

---

## 9. Episode grouping, and why 69 alerts are not 69 incidents

Grouping consecutive alert days per merchant gives **43 merchant-level episodes** across
28 merchants: 11 multi-day and 32 single-day.

That is still an over-count of *incidents*, because the detector has no cross-merchant
grouping at all. Collapsing the two network-wide dates to one incident each:

| Level | Count |
|---|---|
| Raw alerts | 69 |
| Merchant-level episodes, consecutive days | 43 |
| After collapsing 2026-11-05 (15 to 1) and 2026-11-01 (9 to 1) | **about 21** |

Three distinct structures are present, and the output format separates none of them:

1. **Individual merchant episodes** - MER-7175 (5 silent days), MER-2729 (5 days),
   MER-6434 (3 days), and MER-1247, MER-3470, MER-7916, MER-8410 (4 days each).
2. **Simultaneous multi-merchant events** - 2026-11-05 (15 merchants, all 7 categories)
   and 2026-11-01 (9 merchants, 4 categories).
3. **Repeated alerts from one underlying cause** - within the multi-day episodes, and
   across the holiday and network dates for merchants appearing in more than one group.

The full episode table:

| Merchant | Start | End | Days | Reported types |
|---|---|---|---|---|
| MER-1247 | 2026-10-25 | 2026-10-28 | 4 | DROP_VOLUME/SPIKE_AMOUNT |
| MER-3470 | 2026-10-25 | 2026-10-28 | 4 | SPIKE_DECLINED |
| MER-7175 | 2026-10-25 | 2026-10-29 | 5 | INTERRUPTION |
| MER-5199 | 2026-10-26 | 2026-10-26 | 1 | SPIKE_DECLINED |
| MER-7916 | 2026-10-26 | 2026-10-29 | 4 | ATYPICAL_SURGE |
| MER-8410 | 2026-10-26 | 2026-10-29 | 4 | DROP_VOLUME |
| MER-4211 | 2026-10-27 | 2026-10-27 | 1 | SPIKE_DECLINED |
| MER-5693 | 2026-10-27 | 2026-10-27 | 1 | SPIKE_DECLINED |
| MER-3964 | 2026-10-30 | 2026-10-30 | 1 | ATYPICAL_SURGE |
| MER-5446 | 2026-10-31 | 2026-11-01 | 2 | ATYPICAL_SURGE/DROP_VOLUME |
| MER-1247 | 2026-11-01 | 2026-11-01 | 1 | DROP_VOLUME |
| MER-1494 | 2026-11-01 | 2026-11-01 | 1 | DROP_VOLUME |
| MER-2235 | 2026-11-01 | 2026-11-01 | 1 | DROP_VOLUME |
| MER-3470 | 2026-11-01 | 2026-11-01 | 1 | INTERRUPTION |
| MER-4458 | 2026-11-01 | 2026-11-01 | 1 | SPIKE_AMOUNT |
| MER-4952 | 2026-11-01 | 2026-11-01 | 1 | DROP_VOLUME |
| MER-6434 | 2026-11-01 | 2026-11-01 | 1 | DROP_VOLUME |
| MER-9398 | 2026-11-01 | 2026-11-01 | 1 | SPIKE_DECLINED |
| MER-2729 | 2026-11-02 | 2026-11-06 | 5 | DROP_VOLUME/INTERRUPTION |
| MER-4705 | 2026-11-03 | 2026-11-03 | 1 | SPIKE_AMOUNT |
| MER-5446 | 2026-11-03 | 2026-11-03 | 1 | DROP_VOLUME |
| MER-7422 | 2026-11-04 | 2026-11-05 | 2 | SPIKE_AMOUNT/SPIKE_DECLINED |
| MER-1741 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-2976 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-3964 | 2026-11-05 | 2026-11-06 | 2 | ATYPICAL_SURGE/SPIKE_DECLINED |
| MER-4458 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-5446 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-5693 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-6434 | 2026-11-05 | 2026-11-05 | 1 | DROP_VOLUME |
| MER-6681 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-7669 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-7916 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-8163 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-8904 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-9398 | 2026-11-05 | 2026-11-05 | 1 | SPIKE_DECLINED |
| MER-1000 | 2026-11-07 | 2026-11-07 | 1 | ATYPICAL_SURGE |
| MER-4705 | 2026-11-09 | 2026-11-09 | 1 | SPIKE_DECLINED |
| MER-5693 | 2026-11-09 | 2026-11-09 | 1 | SPIKE_AMOUNT |
| MER-8657 | 2026-11-09 | 2026-11-10 | 2 | SPIKE_AMOUNT |
| MER-5940 | 2026-11-10 | 2026-11-10 | 1 | ATYPICAL_SURGE |
| MER-4211 | 2026-11-11 | 2026-11-11 | 1 | SPIKE_AMOUNT |
| MER-6434 | 2026-11-11 | 2026-11-13 | 3 | DROP_VOLUME/INTERRUPTION |
| MER-1494 | 2026-11-12 | 2026-11-12 | 1 | SPIKE_DECLINED |

---

## 10. What this investigation does and does not establish

**Establishes, reproducibly from the repository:** the exact composition of the 69
alerts; that 24 of them fall on two network-wide dates; that all 11 zero-activity days
are alerted by an uncalibrated rule; that no alert comes from a weak reference or a new
merchant; that the 69 alerts correspond to at most about 21 plausible incidents; and
that the Isolation Forest corroborates only a handful of them.

**Does not establish:** whether any individual alert is correct. There are no test
labels. The 9.7% alert rate against a calibrated 1.74% on region A is consistent both
with a test period that genuinely contains more incidents and with over-alerting on
calendar and network effects the detector cannot see. This document deliberately does
not choose between those two readings.

**The single most useful next step** is operator review of the two network-wide dates
and the four zero-activity runs. Those 35 alerts are the cheapest ground truth
available, and confirming or rejecting them would resolve most of the uncertainty about
the 9.7% figure. `generalization_and_deployment_plan.md` section 6 sets out how to
collect that review without contaminating a future evaluation.
