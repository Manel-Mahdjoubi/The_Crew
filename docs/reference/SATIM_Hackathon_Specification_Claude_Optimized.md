# SATIM -- Payment Anomaly Intelligence

## TechnoCraft 2026 \| ENSIA × SATIM \| Participant Specification (Claude-optimized)

> **Purpose:** Build one integrated, locally runnable, AI-powered
> full-stack platform that monitors electronic-payment activity by
> merchant, detects **operational anomalies**, explains them, and helps
> SATIM operators decide what to do.
>
> This is a compact implementation reference derived from the official
> 10-page participant specification. It preserves the requirements and
> constraints; it does **not** prescribe a technology stack or
> algorithm.

## 1. Mission and required outcome

Build a single integrated application containing: - Frontend dashboard
and navigation. - Backend data-processing pipeline and API. - AI
anomaly-detection engine running inside the backend. - Evidence-based
explanations for detected anomalies. - Unified predictions for the
official test set. - Optional high-value operational extensions.

The platform must let an operator move from **network overview →
merchant detail → transactions → anomaly → explanation/action**.

**Important:** Detecting and displaying anomalies is only the baseline.
Strong solutions add useful operational capabilities. Separate
notebooks/scripts that do not integrate into the platform do not satisfy
the requirement.

## 2. Core platform requirements

### 2.1 Data management

-   Load, inspect, clean, and use the provided transaction dataset.
-   Support filtering by merchant, period, merchant category, and
    payment channel.
-   Inspect merchants and their underlying transactions.
-   Document cleaning decisions: valid records, duplicates, missing
    values, negative amounts, and information removed.

### 2.2 Activity monitoring

Provide an interactive dashboard with trends and key indicators, at
minimum: - Transaction activity/count. - Transaction value/amount. -
Rejections and rejection rate. - Changes over time. - Breakdown by
merchant and payment channel. - Detected anomalies.

Choose and justify time granularity (e.g. daily/hourly), priority
indicators, and landing-page layout.

### 2.3 Anomaly detection

-   The AI model must run programmatically inside the backend pipeline.
-   Define and justify the analysis unit (e.g. merchant-day or
    merchant-hour).
-   Define what "normal" means, the model, and the alert threshold.
-   Each detection must include a **criticality level** and a continuous
    **anomaly score**.

Minimum signals to detect: - **S1:** Sudden, large drop in a merchant's
transaction activity. - **S2:** Unusual surge in transaction volume or
amounts. - **S3:** Abnormal rise in rejected-transaction rate. - **S4:**
Unusual interruption of a merchant's activity. - **S5:** Activity
atypical compared with that merchant's own history.

This list is a minimum, not a limit. Create an anomaly taxonomy that
structures and expands these cases.

### 2.4 Explanation

Every anomaly must show: - Merchant. - Affected period. - Indicator
affected. - Observed value versus historical/normal reference. - Main
contributing factors. - Clear plain-language explanation for a
non-technical operator.

Explanations must be grounded in actual computed data, not generic
generated text. Explain how the normal reference is calculated and how
each explanation is supported by evidence.

### 2.5 Navigation

Provide a coherent workflow between: - Global network overview. -
Merchant details. - Transaction records. - Detected anomalies. - Anomaly
explanations.

### 2.6 Backend integration

All dashboard metrics, anomaly detections, and explanations must be
computed by the backend pipeline. Do not paste static notebook outputs
into frontend files or hardcode results.

## 3. Critical terminology and safety rules

-   These are **operational anomalies**, not fraud.
-   Never call, label, or describe events as **"fraud"** anywhere: UI,
    model outputs, explanations, reports, or extensions.
-   Typical events include technical outages, gateway rejections,
    terminal failures, sudden drops, and surges.
-   Never expose `masked_pan` or raw/masked card numbers in public
    outputs or unguarded interfaces.
-   Never use real confidential SATIM/banking data. Use the official
    synthetic dataset.
-   Extensions must respect SATIM data privacy, Algerian data-residency,
    and banking-secrecy constraints where relevant.

## 4. Official dataset

The organizers provide these files at kickoff:

  -----------------------------------------------------------------------
  File                                Contents
  ----------------------------------- -----------------------------------
  `X_train_transactions.csv`          Labelled historical transaction
                                      records, 1 Sep--24 Oct 2026, 35
                                      merchants

  `y_train_labels.csv`                Daily labels: `merchant_id`,
                                      `date`, `is_anomaly`,
                                      `anomaly_type`

  `X_test_transactions.csv`           Unlabelled transactions, 25 Oct--13
                                      Nov 2026 (20 days)

  `y_pred_template.csv`               Required `(merchant_id, date)`
                                      prediction rows; 711 rows
  -----------------------------------------------------------------------

Each transaction row has exactly these seven fields: `merchant_id`,
`masked_pan`, `transaction_date`, `amount`, `payment_channel`,
`transaction_status`, `merchant_category`.

There is no external data dictionary beyond these field names. Explore
actual values carefully.

### Dataset rules

1.  **Official data only:** Do not replace the supplied data with
    self-generated synthetic datasets. Evaluation uses the official
    split.
2.  **Unseen situations:** Test data may include anomaly patterns absent
    from training labels, public-holiday shifts, multi-merchant
    incidents, and newly onboarded merchants. A model that merely
    overfits training labels may fail.
3.  **External references:** Public, non-personal reference data
    (e.g. Algerian public-holiday calendars) may be used if cited.
4.  **Privacy:** Never expose `masked_pan` in public output or
    unprotected interfaces.

## 5. Beyond detection: extensions (17% of total score)

The specification encourages teams to choose, combine, or invent
high-impact operational modules:

-   **E1 -- Short-Term Activity Forecasting ("Look Ahead"):** Forecast
    upcoming daily activity (e.g. next 7 days per merchant and
    network-wide), include uncertainty intervals and historical
    backtesting, and alert on expected drops or capacity peaks.
-   **E2 -- Internal Conversational Analyst ("Ask the Dashboard"):**
    Read-only natural-language Q&A in French/English and/or Algerian
    Darija. Answers must be grounded strictly in computed platform
    metrics and include supporting evidence. Refuse out-of-scope
    questions and "fraud" questions honestly. Architecture must respect
    Algerian data-residency and banking secrecy.
-   **E3 -- Operational Triage & Priority Queue ("What First"):** Group
    simultaneous anomalies with a shared root cause into incidents. Rank
    incidents strictly (1, 2, 3, ...) by business impact, urgency,
    confidence, and actionability. State who should act and what to do
    first; update recovery dynamically without changing raw data.
-   **E4 -- Cross-Merchant Root-Cause Diagnosis & Bank Reporting:**
    Detect correlated outages affecting multiple
    merchants/channels/categories, or generate concise evidence-grounded
    merchant-health briefs for acquiring banks.

Any extension must be integrated into the same platform and use real
backend computations---not mockups.

## 6. Business deliverables (must influence the product)

These are product-design inputs, not decorative slides. For each item,
show exactly which screen, rule, or parameter it changed. A document
that changes nothing in the product scores zero.

-   **B1 -- Anomaly Taxonomy & Impact Matrix:** Define relevant anomaly
    types, their operational meaning, and the business cost of missed
    detections versus false alarms. Must influence criticality levels,
    alert filtering, and evaluation trade-offs.
-   **B2 -- Users & Decisions Map:** Identify platform users, their
    decisions, and what they need to see in the first 10 seconds. Must
    influence landing view and navigation.
-   **B3 -- Value Case:** Quantify platform value to SATIM, comparing
    analyst-review cost with missed-outage/churn impact; state
    assumptions. Must appear in evaluation report and final pitch.
-   **B4 -- Explanation Standard:** Define trusted wording for
    non-technical operators and forbidden terms. Must shape every
    anomaly explanation.

Each business deliverable should be concise (about 1--2 pages); clarity
matters more than length.

## 7. Hackathon process and engineering records

### Client questions

-   Each team has **6 questions** for the SATIM product owner at the
    Client Desk during announced hours.
-   Answers are private to the asking team.
-   Rules/logistics questions are free.
-   Use questions for product ambiguities that materially change
    design---not facts that can be discovered from CSV files.

### Decision Log

Start a Decision Log in the repository from hour 1. - Record major
decisions and alternatives considered. - For each decision: chosen
option, supporting evidence, and what evidence would change the
decision. - Minimum **8 genuine entries** by submission. - Git commit
timestamps must be genuine.

## 8. Test predictions and reproducibility

Submit `y_pred_anomalies.csv`, generated from `y_pred_template.csv`,
with these columns: - `merchant_id` - `date` - `is_anomaly` -
`anomaly_score`

Rules: - Generate predictions by code from `X_test_transactions.csv`. -
Do not manually edit predictions or hardcode particular test
dates/merchants; this is disqualifying. - Preserve the template's
required merchant/date rows. - The evaluation team will start the
platform locally using the README and rerun the pipeline on
`X_test_transactions.csv`. Your pipeline must reproduce submitted
predictions and dashboard metrics.

### Model evaluation

Report on validation splits from `X_train_transactions.csv` and
`y_train_labels.csv`: - Precision. - Recall. - F1. - False-positive
rate. - Precision-recall ranking.

Explain limitations of supervised evaluation on training labels,
especially for unseen holidays, new merchants, gradual drift, and
multi-merchant/systemic outages.

**Strict threshold:** Held-out test episode precision below **0.40**
triggers a strict cap on the automated-detection score.

## 9. Mandatory deliverables

  ------------------------------------------------------------------------
  ID                      Deliverable             Required content
  ----------------------- ----------------------- ------------------------
  **D1**                  Working web platform    Running full-stack app:
                                                  dashboard, activity
                                                  indicators,
                                                  merchant/transaction
                                                  views, detections,
                                                  explanations, extensions

  **D2**                  AI engine               Model source; chosen
                                                  approach compared with
                                                  at least one
                                                  tried/rejected
                                                  alternative; validation
                                                  results; evaluation
                                                  metrics; honest blind
                                                  spots

  **D3**                  Source code and         Complete repository;
                          predictions             cleaning/model pipeline;
                                                  runnable README;
                                                  `y_pred_anomalies.csv`
                                                  matching template

  **D4**                  Technical documentation System architecture,
                                                  module interactions,
                                                  justified stack,
                                                  timestamped Decision Log

  **D5**                  Business pack           B1--B4 and business
                                                  justification for
                                                  extensions

  **D6**                  Final demonstration     Live walkthrough of
                                                  platform, explanations,
                                                  extensions, business
                                                  impact, and jury Q&A
  ------------------------------------------------------------------------

## 10. Evaluation rubric

Overall: **60% IT technical verification + 40% jury evaluation**.

  -----------------------------------------------------------------------
  Criterion                                                        Weight
  ------------------------------ ----------------------------------------
  Data understanding, cleaning,                                       10%
  backend reproducibility        

  Anomaly engine, predictions,                                        25%
  validation, rejected           
  alternative                    

  Integrated core platform,                                           10%
  filters, zero "fraud" wording  

  Value-added extensions:                                              5%
  backend integration and        
  technical quality              

  Architecture, runnable README,                                      10%
  timestamped Decision Log       

  Dashboard UX (10-second                                             10%
  clarity), navigation,          
  non-technical explanations     

  Business pack B1--B4 and                                            10%
  traceability into product      

  Extensions and innovation                                           12%
  (ambition, originality,        
  impact)                        

  Final demo, honest                                                   8%
  limitations, cross-examination 
  Q&A                            

  **Total**                                                      **100%**
  -----------------------------------------------------------------------

The 17% extension opportunity consists of **12% jury value/originality +
5% IT technical execution**.

## 11. Technology and runtime constraints

-   Technology stack is free; justify choices in D4.
-   The entire platform must run locally, end-to-end, using README
    instructions without external manual intervention.
-   All models and extensions must run inside the integrated platform,
    not as disconnected scripts.
-   AI coding assistants are allowed and expected. During Q&A, the team
    must defend its engineering decisions; "the AI wrote it" is not an
    acceptable explanation.

## 12. Suggested implementation checklist

This checklist is a practical ordering of the requirements, not an extra
rule from SATIM.

1.  Inspect all four official CSV files; profile columns, categories,
    statuses, date coverage, merchants, missing values, duplicates, and
    label distribution.
2.  Define data validation/cleaning rules and document them.
3.  Build merchant-time aggregation features (counts, amounts, rejection
    counts/rates, channel/category breakdowns, inactivity).
4.  Establish a time-aware validation strategy using training dates;
    avoid leakage.
5.  Build a baseline detector and compare it with at least one
    alternative. Evaluate precision, recall, F1, false-positive rate,
    and PR ranking.
6.  Address unseen merchants, holidays, drift, and cross-merchant
    incidents; document blind spots.
7.  Build the backend pipeline/API so metrics, predictions, scores, and
    explanations are computed dynamically.
8.  Build the dashboard and operator workflow; verify the first 10
    seconds communicate network health and highest-priority issues.
9.  Integrate at least one useful extension if core requirements are
    stable.
10. Complete B1--B4 and map each to concrete product changes.
11. Generate `y_pred_anomalies.csv` from the template and test data
    using code only.
12. Test a clean local startup using only README instructions; verify
    reproducibility.
13. Prepare D1--D6, the Decision Log (at least 8 entries), demo, and Q&A
    justifications.

## 13. Non-negotiable final checks

-   [ ] One integrated full-stack platform; all computations run through
    backend.
-   [ ] All five minimum anomaly signals (S1--S5) addressed.
-   [ ] Every anomaly has score, criticality, observed/reference values,
    factors, and plain-language explanation.
-   [ ] No use of the word "fraud" to label or describe events in
    product outputs.
-   [ ] No exposure of `masked_pan`; no confidential real banking data.
-   [ ] Official train/test data used; no replacement synthetic dataset.
-   [ ] Predictions generated programmatically and match all template
    rows.
-   [ ] Validation metrics, alternative model, and blind spots
    documented.
-   [ ] At least one extension integrated if pursuing the bonus
    opportunity.
-   [ ] B1--B4 visibly influence product screens/rules/parameters.
-   [ ] At least 8 timestamped Decision Log entries.
-   [ ] README supports reproducible local startup and pipeline rerun.
-   [ ] D1--D6 ready for evaluation.

------------------------------------------------------------------------

**Source:** TechnoCraft 2026, ENSIA × SATIM, *SATIM -- Payment Anomaly
Intelligence: Participant Specification*, 10 pages.
