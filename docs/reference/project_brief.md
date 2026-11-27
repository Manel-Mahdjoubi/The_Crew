# SATIM Payment Intelligence --- Hackathon Roadmap

> **Purpose:** This README is the project brief and implementation
> roadmap for Claude Code and the development team. Use it as the
> central source of project context.
>
> **Challenge:** ENSIA × SATIM --- AI-based monitoring and anomaly
> detection for merchants' electronic payment activity.
>
> **Important:** The official SATIM participant specification and the
> four official CSV files provided at the hackathon take precedence over
> any assumptions or examples in this README. Do not invent dataset
> columns, business rules, results, or SATIM internal procedures.

------------------------------------------------------------------------

## 1. Product Vision

Build an integrated, reproducible, full-stack web platform that helps
SATIM operators:

1.  Monitor electronic payment activity across merchants.
2.  Detect unusual operational behavior.
3.  Explain why an observation is unusual using actual computed
    evidence.
4.  Group related anomalies into possible shared incidents.
5.  Prioritize incidents and recommend what operators should investigate
    first.

The product should follow this operational workflow:

**Observe → Detect → Explain → Correlate → Prioritize → Monitor
recovery**

This is an operational monitoring challenge. It is **not a
fraud-detection challenge**.

### Non-negotiable terminology and privacy rules

-   Never describe an event or prediction as fraud.
-   Never build, label, or present a fraud-detection feature.
-   Use operational language: activity drop, rejection increase,
    interruption, unusual surge, atypical behavior, possible shared
    incident.
-   Do not expose `masked_pan` in the frontend, public API responses,
    logs, screenshots, reports, or demo.
-   If `masked_pan` is useful for internal aggregation (for example,
    distinct-card counts), use it internally and expose only the
    aggregate.
-   Use only the official dataset supplied by the organizers for the
    challenge predictions. Do not replace it with self-generated
    synthetic data.
-   Do not use confidential real banking or SATIM data.
-   Do not send sensitive transaction data to external AI services.
-   All dashboard metrics, detections, explanations, and incident data
    must come from real backend computations. Do not use static mock
    values in the final integrated product.

------------------------------------------------------------------------

## 2. Challenge Requirements

### 2.1 Required monitoring and anomaly signals

The platform must cover at least these five operational signals:

  -----------------------------------------------------------------------
  ID                      Signal                  Description
  ----------------------- ----------------------- -----------------------
  S1                      Sudden activity drop    A merchant's
                                                  transaction activity
                                                  falls substantially
                                                  below its expected
                                                  level.

  S2                      Unusual activity surge  Transaction volume or
                                                  amounts rise unusually.

  S3                      Increased rejection     Rejected transactions
                          rate                    become unusually
                                                  frequent.

  S4                      Activity interruption   A normally active
                                                  merchant has an unusual
                                                  period with no
                                                  activity.

  S5                      Atypical historical     A merchant behaves
                          behavior                unusually compared with
                                                  its own history.
  -----------------------------------------------------------------------

These are minimum signals. Additional signals may be implemented if they
are supported by the official data and can be explained.

### 2.2 Required platform capabilities

The integrated platform should provide:

-   A network-level overview of transaction activity and operational
    indicators.
-   Merchant-level activity trends and breakdowns.
-   Transaction records with appropriate privacy protection.
-   Anomaly detection with a continuous anomaly score and criticality.
-   Explanations grounded in observed values and historical references.
-   Filtering by merchant, period, merchant category, and payment
    channel.
-   Navigation from network overview to merchant details, transaction
    records, and anomaly explanations.
-   A working backend pipeline that computes the displayed information.

### 2.3 Explanation standard

Every anomaly explanation should include, where the data permits:

1.  Merchant.
2.  Date or period.
3.  Affected indicator.
4.  Observed value.
5.  Historical reference or expected baseline.
6.  Main contributing factors.
7.  A plain-language explanation.
8.  Appropriate uncertainty wording and a suggested investigation step.

Do not claim a root cause unless the data proves it. Correlation is
evidence of a possible relationship, not proof of causation.

Example wording:

> Merchant M001 experienced an unusually large decrease in payment
> activity compared with its historical reference. The simultaneous
> increase in rejected transactions may indicate a change in operational
> conditions. Further investigation is recommended.

This is illustrative wording only; values shown in the final product
must be computed from the official data.

------------------------------------------------------------------------

## 3. Evaluation Strategy

The challenge evaluation is split between technical evaluation and jury
evaluation. The weights below are transcribed from the participant
specification and must be checked against the official document if any
discrepancy is found.

  -----------------------------------------------------------------------
  Criterion                                                        Weight
  ------------------------------ ----------------------------------------
  Data understanding, cleaning,                                       10%
  backend reproducibility        

  Anomaly engine, predictions,                                        25%
  validation, comparison with an 
  alternative                    

  Core integrated web platform                                        10%
  and filters                    

  Technical execution of                                               5%
  extensions                     

  Architecture, runnable README,                                      10%
  timestamped Decision Log       

  Dashboard UX, 10-second                                             10%
  clarity, navigation and        
  explanations                   

  Business pack B1--B4 and                                            10%
  traceability                   

  Innovation and business impact                                      12%
  of extensions                  

  Final demo, honest limitations                                       8%
  and Q&A                        

  **Total**                                                      **100%**
  -----------------------------------------------------------------------

### Practical implication

Do not spend all the time on the machine-learning model. The model is
important, but the complete integrated product, reproducibility,
business deliverables, UX, innovation, and demo also contribute
substantially.

Recommended priority:

1.  Reliable data pipeline.
2.  Validated anomaly engine.
3.  Backend integration.
4.  Core dashboard and explanations.
5.  One coherent, fully integrated extension.
6.  Business deliverables and documentation.
7.  Demo and Q&A preparation.

------------------------------------------------------------------------

## 4. Official Dataset

The organizers are expected to provide four official files:

  -----------------------------------------------------------------------
  File                                Description
  ----------------------------------- -----------------------------------
  `X_train_transactions.csv`          Historical labelled transaction
                                      records.

  `y_train_labels.csv`                Daily labels keyed by merchant and
                                      date.

  `X_test_transactions.csv`           Unlabelled transaction records for
                                      the test period.

  `y_pred_template.csv`               Required merchant-date prediction
                                      template.
  -----------------------------------------------------------------------

The participant specification describes:

-   35 merchants in the historical training period.
-   Training transactions covering 1 September to 24 October 2026.
-   Test transactions covering 25 October to 13 November 2026.
-   711 merchant-date rows in the prediction template.
-   Potential unseen anomalies, public-holiday shifts, multi-merchant
    incidents, and newly onboarded merchants absent from training
    labels.

**Do not assume these details are unchanged if the organizers provide a
revised dataset or specification. Inspect the actual files at kickoff.**

### 4.1 Transaction fields

The specification lists these transaction fields:

  -----------------------------------------------------------------------
  Field                               Intended use
  ----------------------------------- -----------------------------------
  `merchant_id`                       Merchant grouping and navigation.

  `masked_pan`                        Internal aggregate calculations
                                      only; never expose it.

  `transaction_date`                  Time-based analysis and daily
                                      aggregation.

  `amount`                            Transaction value indicators.

  `payment_channel`                   Channel-level activity analysis.

  `transaction_status`                Approval/rejection indicators.

  `merchant_category`                 Category-level comparisons and
                                      filters.
  -----------------------------------------------------------------------

Do not invent additional columns. Inspect actual values, formats, and
categories before writing transformations.

------------------------------------------------------------------------

## 5. Implementation Roadmap

### Phase 0 --- Kickoff and project setup

1.  Read the official challenge specification.
2.  Confirm the four official CSV files are available.
3.  Create one shared Git repository.
4.  Agree on the technology stack and API contracts.
5.  Assign team responsibilities.
6.  Create the Decision Log immediately.
7.  Make an initial Git commit.

**Deliverable:** shared repository, agreed architecture, team ownership,
and first Decision Log entry.

### Phase 1 --- Dataset exploration

Before cleaning or training a model, inspect the actual data.

Answer these questions:

-   What are the dimensions of each CSV?
-   What are the column names and data types?
-   What is the actual date range?
-   How many unique merchants exist?
-   Which transaction statuses occur?
-   Which payment channels occur?
-   Which merchant categories occur?
-   Are there missing values?
-   Are there duplicate records?
-   Are amounts zero or negative?
-   Are timestamps consistently formatted?
-   How many positive and negative daily labels exist?
-   Which anomaly types occur?
-   Are some merchants present in test transactions but absent from
    training labels?
-   Does the template contain exactly the expected keys?

Create a data exploration report. Do not train a model until the data's
structure and label meaning are understood.

### Phase 2 --- Data cleaning

Use documented, defensible rules.

  -----------------------------------------------------------------------
  Issue                               Recommended treatment
  ----------------------------------- -----------------------------------
  Missing merchant ID                 Investigate; exclude from
                                      merchant-level analysis if it
                                      cannot be repaired reliably.

  Invalid timestamp                   Report and exclude from time-based
                                      aggregation if it cannot be
                                      repaired.

  Duplicate transaction               Define and document a duplicate
                                      rule before removal.

  Negative amount                     Investigate whether it represents a
                                      refund, reversal, or invalid
                                      record. Do not automatically delete
                                      it.

  Unknown status                      Inspect actual values and define a
                                      transparent treatment.

  Missing category                    Preserve as unknown when
                                      appropriate; do not invent a
                                      category.
  -----------------------------------------------------------------------

Keep a cleaning report with counts and decisions. Apply compatible
cleaning logic to training and test data. Avoid deleting unusual but
potentially meaningful operational observations.

### Phase 3 --- Merchant-day feature engineering

The labels are keyed by `merchant_id` and date. Aggregate
transaction-level data into one row per merchant-day.

Start with features such as:

  -----------------------------------------------------------------------
  Feature                             Meaning
  ----------------------------------- -----------------------------------
  `transaction_count`                 Number of transactions.

  `total_amount`                      Sum of transaction amounts.

  `average_amount`                    Average transaction amount.

  `median_amount`                     Median transaction amount.

  `approved_count`                    Number of approved transactions.

  `rejected_count`                    Number of rejected transactions.

  `rejection_rate`                    Rejected count divided by total
                                      count, when defined.

  `unique_cards`                      Internal count of distinct masked
                                      PAN values; expose only the
                                      aggregate.

  Channel-level counts                Transaction counts by payment
                                      channel.

  `previous_day_count`                Previous day's transaction count.

  `count_change_pct`                  Relative change from the previous
                                      day, with safe handling of zero
                                      denominators.

  `historical_mean_count`             Historical merchant activity
                                      reference.

  `historical_std_count`              Historical variation, when
                                      meaningful.

  `count_deviation`                   Difference from historical
                                      reference.

  `same_weekday_mean`                 Historical reference for the same
                                      weekday, if enough history exists.

  Historical rejection reference      Merchant's historical rejection
                                      behavior.
  -----------------------------------------------------------------------

#### Important: represent zero-activity days

If a merchant has no transactions on a date, a normal group-by
aggregation may omit that merchant-date entirely. Build a complete
merchant-date calendar for the analysis period and fill transaction
counts and sums with zero where appropriate.

For a date with no transactions, rejection rate is undefined because its
denominator is zero. Do not silently represent it as a normal zero
rejection rate.

Zero-activity days are important for detecting S4 --- unusual activity
interruption.

#### Historical features and leakage

For a prediction on date `d`, historical references must not use
information from dates after `d`.

-   Use rolling or expanding calculations based only on past data.
-   Shift historical features when necessary.
-   Fit scalers and transformations on training data only.
-   Never use test labels.
-   Do not use future information in validation features.

Join training features and labels using the exact keys `merchant_id` and
date. Investigate missing label coverage rather than automatically
treating every missing label as normal.

### Phase 4 --- Anomaly detection

Compare at least two approaches and document the evidence for the final
choice.

#### Approach A: Statistical baselines

Start with interpretable merchant-specific baselines:

-   Rolling mean and standard deviation.
-   Median and median absolute deviation.
-   Same-weekday historical reference.
-   Percentage deviation from baseline.
-   Rejection-rate deviation.

A standardized deviation can be calculated as:

`z = (observed_value - historical_mean) / historical_std`

Handle zero or unstable standard deviations with a documented fallback.
A single global threshold may not suit merchants with very different
activity levels.

#### Approach B: Isolation Forest

Use daily behavioral features to detect unusual combinations of
indicators.

Potential features:

-   Transaction count.
-   Total amount.
-   Average amount.
-   Rejection rate.
-   Unique-card aggregate.
-   Change from previous day.
-   Historical deviation.

Isolation Forest is unsupervised and can help identify patterns not
represented in labels. Its raw score is not automatically a calibrated
probability. Document score direction, normalization, and threshold
selection.

#### Approach C: Supervised classification

The historical labels may support a binary classifier predicting
`is_anomaly`.

Possible starting model: Random Forest with class weighting. Other
models may be tested if appropriate.

Do not select a model based on accuracy alone. Anomaly labels may be
imbalanced.

#### Recommended experiment sequence

1.  Implement a statistical baseline.
2.  Evaluate it.
3.  Implement Isolation Forest.
4.  Evaluate it.
5.  If label quality and coverage permit, train a supervised classifier.
6.  Compare approaches on the same chronological validation period.
7.  Select the best approach or a justified hybrid.
8.  Select thresholds using validation evidence.
9.  Document the rejected alternative and why it was rejected.

A hybrid can combine statistical rules, unsupervised scores, and
supervised predictions, but do not combine them blindly. Normalize or
calibrate scores before combining them, and explain the final scoring
logic.

### Phase 5 --- Model validation

Use chronological validation rather than randomly mixing earlier and
later dates when the task is time-dependent.

Report:

-   Precision.
-   Recall.
-   F1 score.
-   False-positive rate.
-   Precision-recall curve or ranking metric such as Average Precision.

Formulas:

-   Precision = TP / (TP + FP)
-   Recall = TP / (TP + FN)
-   F1 = 2 × Precision × Recall / (Precision + Recall)
-   False-positive rate = FP / (FP + TN)

Explain the trade-off between missing operational incidents and
generating excessive false alerts.

The specification warns that the hidden held-out test episode has a
strict detection-score cap if episode precision is below 0.40. The team
cannot calculate hidden test precision without its ground truth. Use
this warning to avoid over-alerting and validate thresholds carefully.

### Phase 6 --- New merchants and unseen situations

The specification warns about unseen anomalies, public-holiday shifts,
multi-merchant incidents, and new merchants without historical labels.

For new merchants:

-   Determine whether transaction history exists even if labels are
    absent.
-   Use a documented fallback baseline only when appropriate.
-   Consider category-level or network-level references where justified.
-   Mark insufficient history clearly.
-   Do not invent a merchant's historical normal behavior.

For public holidays:

-   Consider legitimate changes in activity.
-   Do not automatically classify a holiday-related decline as an
    operational interruption.
-   If using an external public holiday calendar, cite the source in
    documentation.

For multi-merchant incidents:

-   Correlate contemporaneous anomalies by channel, category, anomaly
    type, or other fields actually available.
-   Describe findings as possible shared incidents, not proven root
    causes.

### Phase 7 --- Explanations

Build a deterministic explanation generator from structured backend
evidence before considering a language model.

Each explanation should use actual computed values:

-   Merchant and date.
-   Indicator.
-   Observed value.
-   Historical reference.
-   Deviation.
-   Contributing factors.
-   Criticality.
-   Plain-language interpretation.
-   Suggested investigation step.

Avoid unsupported causal claims. Use wording such as "may indicate", "is
consistent with", and "possible shared incident" when appropriate.

### Phase 8 --- Backend API

Use a backend API to connect the model and data pipeline to the
frontend.

Suggested endpoints (adapt to the final architecture):

``` text
GET /api/dashboard
GET /api/merchants
GET /api/merchants/{merchant_id}
GET /api/transactions
GET /api/anomalies
GET /api/incidents
GET /api/incidents/{incident_id}
```

All values must be computed from official data and the backend pipeline.
Do not return `masked_pan`.

### Phase 9 --- Frontend and operator workflow

Recommended pages:

1.  **Network Overview**
    -   Transaction activity and value.
    -   Rejection rate.
    -   Active anomalies.
    -   Affected merchants.
    -   Trends over time.
    -   Channel/category breakdown.
    -   Top priority incidents.
2.  **Merchant Explorer**
    -   Searchable merchant table.
    -   Merchant category.
    -   Transaction count and amount.
    -   Rejection rate.
    -   Anomaly score/status.
    -   Filters by merchant, period, category, and channel.
3.  **Merchant Details**
    -   Historical activity.
    -   Daily transaction volume.
    -   Total amount.
    -   Rejection-rate trend.
    -   Channel breakdown.
    -   Anomaly history.
4.  **Transactions**
    -   Date/time.
    -   Amount.
    -   Payment channel.
    -   Transaction status.
    -   Merchant category.
    -   Never display masked PAN.
5.  **Anomaly Explorer**
    -   Merchant.
    -   Date.
    -   Anomaly type.
    -   Indicator and observed value.
    -   Historical reference.
    -   Criticality.
    -   Continuous anomaly score.
    -   Evidence-based explanation.
6.  **Incident Intelligence**
    -   Grouped alerts.
    -   Affected merchants and channels.
    -   Priority rank.
    -   Impact, urgency, confidence and actionability.
    -   Suggested action.
    -   Recovery state.

The interface should help an operator understand the network situation
within approximately 10 seconds.

------------------------------------------------------------------------

## 6. Recommended Innovation: E3 + E4

The recommended extension is a combined **Incident Intelligence** module
implementing:

-   E3 --- Operational Triage & Priority Queue.
-   E4 --- Cross-Merchant Root-Cause Diagnosis / Bank Reporting.

This is a recommendation, not a mandatory choice. Build it only after
the core platform works.

### 6.1 Cross-merchant correlation

For every anomaly, collect only fields supported by the data:

-   Merchant ID.
-   Date/time or daily period.
-   Anomaly type.
-   Payment channel.
-   Merchant category.
-   Severity.
-   Anomaly score.

Possible grouping logic:

1.  Identify anomalies within the same time window.
2.  Compare their payment channels.
3.  Compare anomaly types.
4.  Check shared categories or other available attributes.
5.  Group alerts only when the evidence meets documented criteria.
6.  Explain why they were grouped.

If the dataset only provides daily dates, do not claim minute-level
simultaneous incidents. State the temporal resolution honestly.

### 6.2 Incident priority

Use a transparent score based on:

-   Impact.
-   Urgency.
-   Confidence.
-   Actionability.

Example formula (weights are proposed starting values, not prescribed by
SATIM):

`Priority = 0.40 × Impact + 0.25 × Urgency + 0.20 × Confidence + 0.15 × Actionability`

Normalize components to a consistent scale, such as 0--100.

Potential impact factors:

-   Number of affected merchants.
-   Transaction volume affected.
-   Percentage of activity lost.
-   Severity of rejection increase.

Potential urgency factors:

-   Recency.
-   Whether the event is worsening.
-   Whether it remains active.

Potential confidence factors:

-   Strength of historical deviation.
-   Number of independent signals.
-   Consistency across affected merchants.

Potential actionability factors:

-   Whether a useful investigation step can be recommended.
-   Whether evidence narrows the issue to a channel, category, or
    merchant group.

Document the formula, weights, assumptions, and limitations.

### 6.3 Incident lifecycle and recovery

Suggested states:

1.  Detected.
2.  Active.
3.  Recovering.
4.  Resolved.

Define recovery criteria using computed indicators and documented
thresholds. Keep incident status separate from raw transactions and
original predictions. Never mutate raw data to represent recovery.

### 6.4 Alternative extensions

Other possible extensions are:

-   E1: Short-term activity forecasting for the next seven days with
    uncertainty intervals and historical backtesting.
-   E2: Internal read-only conversational analyst, strictly grounded in
    computed platform metrics, with out-of-scope refusals and no
    external sensitive-data transmission.

Do not attempt all four extensions in a three-day hackathon. One
complete and integrated extension is preferable to several mockups.

------------------------------------------------------------------------

## 7. Mandatory Business Deliverables

The specification requires four business deliverables. They must
influence actual product decisions, not exist only as documents.

### B1 --- Anomaly Taxonomy & Impact Matrix

Document:

-   Anomaly types.
-   Operational meaning.
-   Criticality.
-   Cost of missing an event.
-   Cost of a false alarm.
-   How the taxonomy affects severity, filters, thresholds, and
    priority.

### B2 --- Users & Decisions Map

Identify the likely users, their decisions, and what each needs to see
first.

Potential roles to validate with the product owner:

  -----------------------------------------------------------------------
  User                    Decision                Information needed
  ----------------------- ----------------------- -----------------------
  Network operations      What needs              Network overview and
  analyst                 investigation?          priority queue

  Merchant support        Which merchant needs    Merchant detail and
  operator                attention?              history

  Technical operations    What should be checked? Channel patterns and
  team                                            incident evidence

  Operations manager      How serious is the      Impact, affected
                          situation?              merchants, recovery
  -----------------------------------------------------------------------

Do not present these as confirmed SATIM internal job titles unless the
product owner confirms them.

### B3 --- Value Case

Estimate analyst review effort and the potential impact of missed
operational incidents.

Use explicit assumptions. Never present invented values as SATIM's
actual costs.

Example:

-   100 alerts per day.
-   5 minutes per manual review.
-   500 minutes, or 8 hours 20 minutes, of review effort per day.
-   If grouping reduces duplicate reviews by an assumed 40%, estimated
    time saved is 200 minutes per day.

Label this as an illustrative scenario, not a measured SATIM saving.

### B4 --- Explanation Standard

Define:

-   Preferred terminology.
-   Forbidden terminology.
-   How to communicate uncertainty.
-   How to show historical references.
-   How to recommend investigation.

Never use fraud-related wording.

### Business-to-product traceability

Create a traceability table:

  Deliverable   Required product influence
  ------------- -----------------------------------------------
  B1            Severity rules, filters, and priority scoring
  B2            Landing page and navigation
  B3            Value indicators and incident prioritization
  B4            Every anomaly and incident explanation

A business document that changes no product screen, rule, or parameter
does not demonstrate traceability.

------------------------------------------------------------------------

## 8. Recommended Technology Stack

The specification does not mandate a particular stack. The following is
a practical recommendation for a short hackathon.

  -----------------------------------------------------------------------
  Layer                   Recommendation          Purpose
  ----------------------- ----------------------- -----------------------
  Data processing         Python, Pandas, NumPy   Loading, cleaning,
                                                  aggregation and
                                                  features

  Machine learning        Scikit-learn            Baselines, Isolation
                                                  Forest, supervised
                                                  models

  Backend                 FastAPI                 REST API and pipeline
                                                  integration

  Frontend                React + Vite            Interactive web
                                                  application

  Styling                 Tailwind CSS            Fast UI development

  Charts                  Recharts                Activity and trend
                                                  visualizations

  Storage                 CSV initially; SQLite   Reproducible data and
                          if needed               incident state
  -----------------------------------------------------------------------

Avoid unnecessary infrastructure and dependencies. A single backend and
frontend are sufficient unless a demonstrated requirement justifies more
complexity.

### Suggested repository structure

``` text
satim-payment-intelligence/
├── backend/
│   ├── main.py
│   ├── api/
│   │   ├── dashboard.py
│   │   ├── merchants.py
│   │   ├── anomalies.py
│   │   └── incidents.py
│   ├── data/
│   │   ├── loader.py
│   │   ├── cleaning.py
│   │   └── aggregation.py
│   ├── features/
│   │   └── engineering.py
│   ├── models/
│   │   ├── baseline.py
│   │   ├── isolation_forest.py
│   │   ├── supervised.py
│   │   └── detector.py
│   ├── explanations/
│   │   └── generator.py
│   ├── extensions/
│   │   ├── correlation.py
│   │   ├── incidents.py
│   │   └── prioritization.py
│   ├── pipeline.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   └── App.jsx
│   └── package.json
├── data/
│   ├── X_train_transactions.csv
│   ├── y_train_labels.csv
│   ├── X_test_transactions.csv
│   └── y_pred_template.csv
├── outputs/
│   ├── y_pred_anomalies.csv
│   └── daily_features.csv
├── business/
│   ├── B1_anomaly_taxonomy.md
│   ├── B2_user_decisions.md
│   ├── B3_value_case.md
│   └── B4_explanation_standard.md
├── docs/
│   ├── architecture.md
│   ├── decision_log.md
│   └── model_evaluation.md
└── README.md
```

This is a suggested structure. Simplify it if needed, but keep the data
pipeline, model, backend, frontend, business documents, and outputs
organized.

------------------------------------------------------------------------

## 9. Prediction File Requirements

The final prediction file must be named:

`y_pred_anomalies.csv`

Required columns:

``` csv
merchant_id,date,is_anomaly,anomaly_score
```

Requirements:

-   Match all merchant-date keys in `y_pred_template.csv`.
-   Preserve the template's expected rows and key coverage.
-   `is_anomaly` must be a binary decision.
-   `anomaly_score` must be continuous and numeric.
-   Generate the file programmatically from `X_test_transactions.csv`.
-   Do not manually edit predictions.
-   Do not hardcode test dates, merchant IDs, or expected answers.
-   Document how the continuous score is calculated.
-   Do not describe an uncalibrated anomaly score as a probability.

Before submission, automatically verify row count, missing keys,
duplicate keys, extra keys, null predictions, and valid score values.

------------------------------------------------------------------------

## 10. Reproducibility and Documentation

The IT team should be able to reproduce the project locally using the
README.

A clean setup should explain:

1.  Required software and versions.
2.  How to install backend dependencies.
3.  How to install frontend dependencies.
4.  Where to place the four official CSV files.
5.  How to run the cleaning and feature pipeline.
6.  How to train or load the model.
7.  How to generate `y_pred_anomalies.csv`.
8.  How to start the backend.
9.  How to start the frontend.
10. How to run tests.

No manual notebook execution, copy/paste, or hidden setup should be
required.

### Decision Log

Start the Decision Log in the first hour. The specification requires at
least eight genuine decisions, each recording:

-   Date/time or genuine commit reference.
-   Problem or decision.
-   Options considered.
-   Selected decision.
-   Evidence or reason.
-   What new evidence would change the decision.

Potential decision topics:

1.  Transaction-level versus merchant-day analysis.
2.  Global versus merchant-specific baseline.
3.  Statistical baseline versus Isolation Forest.
4.  Supervised model versus unsupervised model.
5.  Chronological versus random validation.
6.  Treatment of missing merchant-days.
7.  Deterministic explanations versus an LLM.
8.  Selection of E3/E4 or another extension.

Do not fabricate timestamps or pretend a decision was made before it was
actually made. Use genuine Git commits.

------------------------------------------------------------------------

## 11. Three-Day Execution Plan

Adjust the hours to the actual event timetable. Preserve the milestones
even if the schedule changes.

### Day 1 --- Data and anomaly engine

  -----------------------------------------------------------------------
  Work block              Task                    Milestone
  ----------------------- ----------------------- -----------------------
  Kickoff                 Read specification,     Team organized
                          create repository,      
                          divide work             

  Early                   Explore four CSV files  Data exploration report

  Middle                  Clean and aggregate     Merchant-day feature
                          transactions            table

  Middle                  Implement statistical   First predictions
                          detector                

  Late                    Implement Isolation     Second approach
                          Forest or supervised    
                          alternative             

  Late                    Chronological           Model comparison
                          validation and          
                          comparison              

  End                     Generate test           Initial valid
                          predictions             prediction file
  -----------------------------------------------------------------------

**End-of-day milestone:** a reproducible data pipeline and at least one
working, evaluated detector.

### Day 2 --- Integrated application and innovation

  -----------------------------------------------------------------------
  Work block              Task                    Milestone
  ----------------------- ----------------------- -----------------------
  Early                   Implement FastAPI       Backend available
                          endpoints               

  Early                   Build network overview  Core dashboard
                          and merchant pages      

  Middle                  Build anomaly explorer  Complete anomaly
                          and explanations        workflow

  Middle                  Implement               Possible shared
                          cross-merchant          incidents
                          correlation             

  Late                    Implement priority      Incident Intelligence
                          queue and recovery      

  End                     Integrate and test all  Working end-to-end
                          components              platform
  -----------------------------------------------------------------------

**End-of-day milestone:** an operator can inspect the network, open a
merchant, see an anomaly explanation, and inspect related incidents.

### Day 3 --- Quality, business, submission and demo

  -----------------------------------------------------------------------
  Work block              Task                    Milestone
  ----------------------- ----------------------- -----------------------
  Early                   End-to-end testing      Working application

  Early                   Refine thresholds and   Final model
                          predictions             

  Middle                  Verify prediction       Correct output file
                          template                

  Middle                  Complete B1--B4         Business pack

  Middle                  Complete architecture   Technical documentation
                          and Decision Log        

  Late                    Test README from clean  Reproducibility
                          setup                   

  Late                    Prepare demo and Q&A    Final presentation

  Final                   Bug fixes and           Submission-ready
                          submission check        project
  -----------------------------------------------------------------------

------------------------------------------------------------------------

## 12. Team Responsibilities

For a five-person team, a possible division is:

  -----------------------------------------------------------------------
  Role                                Responsibilities
  ----------------------------------- -----------------------------------
  AI/Data Lead                        Exploration, cleaning, feature
                                      engineering, models, validation,
                                      predictions

  Backend Developer                   FastAPI, data pipeline integration,
                                      API endpoints, explanations

  Frontend Developer                  React, dashboard, charts, merchant
                                      pages, anomaly explorer

  Innovation Engineer                 Correlation, incident grouping,
                                      priority scoring, recovery

  Product/Integration Lead            B1--B4, Decision Log, architecture,
                                      testing, README, demo
  -----------------------------------------------------------------------

For a three-person team:

-   Person 1: Data science and anomaly detection.
-   Person 2: Backend, integration and incident logic.
-   Person 3: Frontend, business documentation and demo.

Everyone should understand the overall architecture and model. Do not
allow the AI work to remain isolated in a notebook while the frontend
becomes a disconnected mockup.

------------------------------------------------------------------------

## 13. Six Questions for the SATIM Product Owner

Use the six client questions for product ambiguities that cannot be
answered by inspecting the CSV files.

1.  Which operational teams or roles are the primary users, and who is
    expected to act on a critical alert?
2.  How should SATIM distinguish a high-impact operational incident from
    a low-impact merchant-level deviation?
3.  When multiple merchants experience related anomalies, what
    operational information would help determine whether they should be
    treated as one incident?
4.  Should the platform provide suggested investigation procedures for
    each anomaly type, and are there existing procedures to follow?
5.  What criteria should the platform use to consider an incident
    recovering or resolved?
6.  For a production-oriented design, what restrictions apply to data
    storage, deployment location, access control, and external AI
    services?

These are proposed questions, not statements about SATIM's internal
processes. If the organizers have already answered one, use the question
for another unresolved product decision.

------------------------------------------------------------------------

## 14. Claude Code Instructions

Use Claude Code as a development assistant. Work module by module. Do
not ask it to generate the entire project in one prompt.

### General rules for Claude Code

-   Read this README before making changes.
-   Inspect the existing repository before modifying files.
-   Do not invent CSV columns or dataset values.
-   Ask for the actual CSV files if they are not available.
-   Do not replace official data with generated synthetic data.
-   Never use fraud-related terminology for detections.
-   Never expose `masked_pan`.
-   Do not hardcode dashboard metrics, predictions, merchant IDs, or
    test dates.
-   Do not use future information in historical features or validation.
-   Keep code simple, testable, and reproducible.
-   Explain important implementation choices.
-   Add tests for critical data transformations and calculations.
-   Do not introduce unnecessary dependencies.
-   Do not claim a feature is complete until it has been run and tested.
-   Keep frontend and backend integration real.
-   Ask before making large architectural changes.
-   Record significant engineering decisions in `docs/decision_log.md`.

### Prompt 1 --- Dataset exploration

``` text
Read the project README and inspect the four official SATIM CSV files.

Do not train a model or modify the data yet.

Report:
- Dimensions and columns
- Data types
- Date ranges
- Unique merchants
- Statuses, channels and categories
- Missing values and duplicates
- Amount anomalies
- Label distribution and anomaly types
- Template key coverage
- Potential data-quality and leakage risks

Do not invent values. Cite actual file names and observed results.
```

### Prompt 2 --- Feature engineering

``` text
Implement a reproducible merchant-day feature engineering pipeline
using the official transaction files.

Include transaction counts, amount indicators, approval/rejection
counts and rates, internal unique-card aggregates, and channel
statistics where supported by the data.

Create a complete merchant-date calendar so zero-activity days
can be represented.

Do not expose masked_pan.

Prevent future information leakage in all historical features.
Document each feature and add tests.
```

### Prompt 3 --- Model comparison

``` text
Implement and compare a statistical baseline detector and
Isolation Forest using the engineered merchant-day features.

If the labels support it, also evaluate a supervised classifier.

Use chronological validation. Report precision, recall, F1,
false-positive rate, and precision-recall ranking.

Do not select based on training accuracy. Explain threshold
selection, limitations, and the rejected alternative.
```

### Prompt 4 --- Backend integration

``` text
Integrate the data pipeline, anomaly detector, explanations,
and incident module into FastAPI.

Create endpoints for network dashboard metrics, merchants,
merchant details, transactions, anomalies, and incidents.

All returned values must be computed from the official dataset
and pipeline. Never return masked_pan. Add tests for the endpoints.
```

### Prompt 5 --- Frontend integration

``` text
Build the React dashboard using the real FastAPI endpoints.

Implement network overview, merchant explorer, merchant details,
transactions, anomaly explanations, and incident intelligence.

Support filters by merchant, period, category, and payment channel.

Do not hardcode metrics, alerts, merchant data, or charts.
Show loading and error states. Never display masked_pan.
```

### Prompt 6 --- Code and requirement review

``` text
Review the complete repository against the official SATIM
challenge requirements and this README.

Identify and prioritize:
- Missing deliverables
- Data leakage
- Hardcoded predictions or metrics
- Static frontend mockups
- Privacy problems
- Incorrect template matching
- Weak validation
- Unsupported root-cause claims
- Missing business-to-product traceability
- Reproducibility and setup problems

Return a prioritized issue list with file references.
Do not modify files until I approve the proposed changes.
```

------------------------------------------------------------------------

## 15. Final Demo Plan

Aim for a clear five-to-seven-minute story.

1.  **Problem:** Explain the operational monitoring challenge.
2.  **Network overview:** Show activity, rejection rates, anomalies and
    affected merchants.
3.  **Anomaly explanation:** Open a merchant and show observed values
    against historical references.
4.  **Innovation:** Demonstrate multiple related alerts grouped into a
    possible shared incident.
5.  **Priority:** Show why the highest-priority incident should be
    investigated first.
6.  **Technical credibility:** Explain the model, validation, prediction
    file and reproducibility.
7.  **Business value:** Explain how the platform can reduce duplicate
    investigation effort and help operators respond faster, using
    explicit assumptions.

Do not begin with a long algorithm lecture. Show the operator problem
and the product first, then defend the technical choices.

### Questions to prepare for

-   Why did you choose this model?
-   Why not rely only on supervised learning?
-   How do you calculate normal activity for each merchant?
-   How do you prevent false alerts?
-   How do you explain a detection?
-   How do you group related merchant anomalies?
-   How is incident priority calculated?
-   How do you determine recovery?
-   How do you protect sensitive information?
-   Can the IT team reproduce the predictions and dashboard locally?

------------------------------------------------------------------------

## 16. Final Submission Checklist

### Data engineering

-   [ ] Explore all four official CSV files.
-   [ ] Inspect statuses, channels and merchant categories.
-   [ ] Document missing values and duplicates.
-   [ ] Apply documented cleaning rules.
-   [ ] Generate merchant-day features.
-   [ ] Represent zero-activity merchant-days.
-   [ ] Join labels correctly.
-   [ ] Prevent future information leakage.

### AI engine

-   [ ] Implement statistical baseline detector.
-   [ ] Try at least one alternative model.
-   [ ] Use chronological validation.
-   [ ] Calculate precision, recall and F1.
-   [ ] Calculate false-positive rate.
-   [ ] Evaluate precision-recall ranking.
-   [ ] Justify thresholds.
-   [ ] Generate continuous anomaly scores.
-   [ ] Address new merchants and unseen situations.

### Backend and frontend

-   [ ] Build FastAPI backend.
-   [ ] Connect frontend to real backend APIs.
-   [ ] Build network overview.
-   [ ] Build merchant explorer and details.
-   [ ] Build transaction view without masked PAN.
-   [ ] Build anomaly explorer.
-   [ ] Generate evidence-based explanations.
-   [ ] Implement required filters.

### Innovation

-   [ ] Implement cross-merchant correlation.
-   [ ] Group related alerts into incidents.
-   [ ] Calculate priority using justified factors.
-   [ ] Recommend investigation actions.
-   [ ] Implement recovery lifecycle.
-   [ ] Display incidents in the integrated dashboard.

### Business and documentation

-   [ ] Complete B1 taxonomy and impact matrix.
-   [ ] Complete B2 users and decisions map.
-   [ ] Complete B3 value case with explicit assumptions.
-   [ ] Complete B4 explanation standard.
-   [ ] Link every business deliverable to product changes.
-   [ ] Record at least eight genuine decisions.
-   [ ] Document architecture and stack justification.
-   [ ] Document model selection, validation and limitations.

### Submission

-   [ ] Generate `y_pred_anomalies.csv` programmatically.
-   [ ] Match all template merchant-date pairs.
-   [ ] Verify row count, keys, duplicates and missing values.
-   [ ] Verify continuous numeric anomaly scores.
-   [ ] Test complete setup from README.
-   [ ] Test backend and frontend together.
-   [ ] Prepare final demonstration.
-   [ ] Prepare technical and business Q&A.

------------------------------------------------------------------------

## 17. Final Strategy

The recommended target for a three-day hackathon is:

-   **Strong core:** a reliable, validated anomaly engine.
-   **Complete product:** an integrated operational dashboard connected
    to the real backend.
-   **Standout innovation:** Incident Intelligence combining E3 and E4.
-   **Business justification:** B1--B4 directly influencing product
    behavior.
-   **Technical credibility:** reproducible predictions, clear
    architecture, tests, and a genuine Decision Log.

Prioritize a complete, defensible, working solution over several
unfinished extensions.

**Start by inspecting the official CSV files. Never assume the data
matches an example in this README.**
