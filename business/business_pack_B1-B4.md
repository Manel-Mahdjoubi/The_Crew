**SATIM Payment Anomaly Intelligence: the Business Pack explained**

Business deliverables B1–B4 · TechnoCraft 2026 · ENSIA × SATIM

**Before the sections: how B1–B4 depend on each other**

The four deliverables are not four separate documents. They answer four questions about one product, the ranked incident queue, and each one uses the answer of another. Reading them in this order makes every rule easier to defend.

| **Section**             | **Question it answers**                                 | **What it fixes in the product**                       | **Uses**                      | **Feeds**                                                              |
| ----------------------- | ------------------------------------------------------- | ------------------------------------------------------ | ----------------------------- | ---------------------------------------------------------------------- |
| B2 Users and decisions  | Who opens the platform, and what decision do they take? | Landing view, owner and first action, navigation       | —                             | B1 (which decisions criticality must support), B4 (who reads the text) |
| B1 Taxonomy and impact  | What counts as a problem, and how big is it?            | Categories, criticality, impact score, thresholds      | B2                            | E3 ranking, B3 (payments affected), B4 (category names)                |
| B4 Explanation standard | How is each incident said so that people act on it?     | Explanation text, forbidden words, confidence in words | B1, B2                        | Trust and adoption, without which B3 is not realised                   |
| B3 Value case           | What is it worth, and how do we prove it?               | DZD at risk, KPIs, cost settings, ROI                  | B1 estimates, B2 time savings | Pilot go/no-go decision                                                |

**Labels used throughout.** **\[Built\]** = in the platform's code today. **\[Assumption\]** = a planning value, not SATIM data. **\[Illustrative\]** = a worked example with invented but realistic numbers. **\[Proposed\]** = a product change we recommend. **\[To validate\]** = information we do not have and must confirm with SATIM or with our detection team. Worked examples use the real formulas of prioritization.py, so their scores can be reproduced.

**B1 — Anomaly taxonomy and impact matrix**

**Spec question:** which anomaly types matter, what does each mean operationally, and what does a miss cost compared with a false alarm? In the product, B1 appears in criticality levels, alert filtering and evaluation trade-offs.

**A. Objective and business purpose**

B1 is SATIM's shared vocabulary for payment problems. It names each kind of problem, says how serious it is, and turns "how big is this incident?" into a number. Without it, a promotion day and a stopped terminal look equally urgent. The business problem B1 solves is attention: it puts SATIM's limited analyst time where a missed incident costs most. Its value is a queue ordered by business consequence rather than by statistical oddity.

**B. Detailed explanation**

**1\. Seven categories, one per operational situation**

| **Category**       | **Signal** | **Operational meaning**                                      | **Criticality \[Proposed\]** | **Threshold stance \[Proposed\]** |
| ------------------ | ---------- | ------------------------------------------------------------ | ---------------------------- | --------------------------------- |
| Interruption       | S4         | No or almost no card payments                                | Critical                     | Favour recall                     |
| Activity drop      | S1         | Payments fall sharply without stopping                       | High                         | Balanced                          |
| Rejection increase | S3         | Much larger share of payments declined                       | High                         | Balanced                          |
| Volume surge       | S2         | Far more transactions than usual                             | Medium                       | Favour precision                  |
| Amount surge       | S2         | Total amount far above usual                                 | Medium                       | Favour precision                  |
| Atypical pattern   | S5         | Overall pattern unusual, nothing extreme                     | Low                          | Favour precision                  |
| Normal             | —          | Within the usual level, holidays and weekly pattern included | No alert                     | —                                 |

• **Criticality today \[Built\].** The detector sets criticality from the anomaly score: critical at 98 or more, high at 95 or more (D-017, provisional). The column above is B1's proposal: a minimum criticality for each category.

• **How a signal is decided \[Built in the detector; thresholds provisional\].** Each merchant-day is compared with a reference computed only from earlier days: the merchant's own 28-day history, an expanding history for newer merchants, or its category when it has too little history (reference_method). S5 comes from a multivariate Isolation Forest: the combination of indicators is unusual even though no single one is extreme. For S1–S4, a check fires from 2 standard deviations away from the reference; its score is 100 × the deviation ÷ 6, capped at 100, and a day is flagged at a score of 95, about 5.7 standard deviations. A day without activity scores 50 + 5 × the merchant's usual daily count. On a public holiday, the drop and no-activity scores are halved.

• **Why "Normal" is a category.** Declaring the weekly pattern and holidays normal stops alerts every Friday or holiday: the cheapest false-alarm filter.

• **Why surge is split in two.** Many more transactions suggests a promotion or traffic spike; a much larger total suggests a few unusually large payments. Different checks.

**2\. From merchant signals to shared incidents \[Built, E4\]**

One failing channel produces many merchant alerts on the same day, so B1 adds two shared categories, set by rules in CorrelationConfig:

• **Shared channel rejection (Critical):** ≥ 3 merchants with a rejection signal, each with ≥ 50% of its declines on one channel, while that channel's rejection rate across all merchants is at least 4 standard deviations (z ≥ 4) above its own previous 28 days. The "Unknown" channel is excluded. **Why:** 3 merchants is the smallest group that is more than a coincidence; 50% makes the channel the common factor; z ≥ 4 is a deliberately high bar, because a false "channel down" alert mobilises a technical team.

• **Shared category activity loss (High):** ≥ 3 merchants of one category with a drop or interruption signal, the category ≥ 30% below expected and ≥ 15 points worse than the whole network. **Why:** the 15-point margin separates a category problem from a holiday or a demand dip that hits everyone.

• **Single-merchant episodes and S5:** a merchant's flagged days of the same family on consecutive days form one incident; a normal day is never bridged. S5 cannot start a shared incident, is excluded with fewer than 7 days of history, and is attached to an adjacent episode as supporting evidence or kept as a low-confidence incident.

**3\. Impact: "how big" as a number \[Built formula; Proposed bases\]**

Impact = **base for the kind of problem** + **payments affected** (up to +30, reached at 100 payments) + **merchants involved** (up to +20, reached at 10 merchants), capped at 100. Payments affected = shortfall, excess declines or excess transactions against the level frozen at the incident's start.

| **Incident type**             | **Base in code today \[Built, stand-in\]** | **B1 base \[Proposed\]** | **Why this order**                             |
| ----------------------------- | ------------------------------------------ | ------------------------ | ---------------------------------------------- |
| Shared channel rejection      | 50                                         | 70                       | Many merchants, one fix, payments blocked      |
| Merchant interruption         | 50                                         | 55                       | Payments stop entirely                         |
| Shared category activity loss | 40                                         | 50                       | Several merchants, cause less clear            |
| Merchant rejection increase   | 50                                         | 45                       | Payments fail, but some go through             |
| Merchant activity drop        | 40                                         | 35                       | Payments fall, merchant still trading          |
| Merchant surge                | 25                                         | 15                       | Often a business event; rarely blocks payments |
| Atypical pattern (S5)         | 10                                         | 10                       | Weakest evidence, nothing extreme              |

**C. Business justification**

• **Seven categories, not two.** "Anomaly / normal" cannot be routed: an interruption goes to merchant support, a channel failure to technical operations. Seven categories match seven different first actions; more would split the queue without changing what anyone does.

• **Rules for grouping, not a second model.** Every grouping threshold is a logged setting (D-020 to D-024), so an operator can verify any incident by hand.

• **Impact counts payments, not model scores.** The model's anomaly score says how unusual a day is, not how many payments failed. B1 deliberately ranks by payments and merchants, the units SATIM is accountable for.

• **Threshold stance follows the cost of error.** A missed interruption can block ≈ 1 M DZD of payments a day \[Illustrative: 200 × 5,000 DZD\]; a false alarm costs ≈ 355 DZD \[Assumption: 15 min × 1,420 DZD/h\]. At about 2,800 to 1, Critical types favour recall and surges favour precision.

**D. Practical example \[Illustrative, computed with the code's formulas and the B1 bases\]**

| **Same day, three incidents**                                                               | **Base** | **Payments affected** | **Merchants**       | **Impact**   |
| ------------------------------------------------------------------------------------------- | -------- | --------------------- | ------------------- | ------------ |
| Channel rejection: 4 flagged merchants, 6 with declines on the channel, 180 excess declines | 70       | +30 (≥ 100)           | +11.1 (6 merchants) | 100 (capped) |
| Interruption: usual 120 payments a day, 3 today, so 117 missing                             | 55       | +30                   | +0                  | 85           |
| Volume surge: usual 80, 200 today, so 120 extra                                             | 15       | +30                   | +0                  | 45           |

**What the operator sees:** the channel incident first (technical operations), the interruption second (merchant support), the surge far below. With today's stand-in bases the interruption scores 80 and the surge 55: same order, but a smaller gap than the real cost difference. **Holiday check:** three grocery merchants 35% below expected while the network is 5% below → 30-point gap → category incident; network also 30% below → 5-point gap → no incident.

**E. Risks, limitations and reliability**

• **False positives:** a promotion flagged as a surge, a planned closure as an interruption. Mitigation: low surge base; first action checks for a known event.

• **False negatives:** a slow decline that never crosses the detector's threshold. A channel problem at only 2 merchants is not missed: it shows as two merchant incidents.

• **Cap saturation \[To validate\]:** with a base of 70, a shared channel incident with 100 excess declines and 2+ merchants reaches the cap of 100; ties are broken by urgency, impact, then incident id. The pilot should check whether larger ones need to be told apart.

• **Assumptions:** bases are proposals (code: stand-ins, D-027); payments affected is an estimate, never an accounting loss; precision and recall per category are not yet reported \[Proposed\].

**B2 — Users and decisions map**

**Spec question:** who opens the platform, what decision do they take, and what must they see in the first 10 seconds? In the product, B2 appears in the landing view and navigation.

**A. Objective and business purpose**

B2 designs the platform around decisions instead of data. A tool built "for everyone" shows everything and helps no one decide. B2 names four users, the one decision each must take, and the minimum each must see. The business problem it solves is hand-offs and hesitation: an incident that sits unowned, or an analyst who must open five screens to know what to do. Its value is time: the right person acts first, on the right incident.

**B. Detailed explanation**

| **User**                             | **Decision**                           | **Must see in the first 10 seconds**                                         |
| ------------------------------------ | -------------------------------------- | ---------------------------------------------------------------------------- |
| Network operations analyst (primary) | Which incident first, and who takes it | Ranked queue 1, 2, 3 with type, merchants, status, one-line reason           |
| Technical team (channel, gateway)    | Is a channel failing, since when?      | Channel, merchants involved, rejection rate against usual, recovering or not |
| Merchant support                     | Which merchant to contact, about what  | Merchant, what changed, first check                                          |
| Operations manager                   | Escalate or not                        | Open critical incidents and those waiting too long                           |

• **The landing view is the queue \[Built\].** Right below the network pulse, the overview lists "What needs attention first": open incidents sorted by priority_rank, a strict order 1, 2, 3… with no ties: equal scores are broken by urgency, then impact, then incident id. The test period is listed first because it is the operational queue.

• **Priority = 0.40 impact + 0.25 urgency + 0.20 confidence + 0.15 actionability \[Built; weights provisional, D-025 to D-029\].** Impact (B1) gets the largest weight because it is the business consequence. Urgency follows the status: detected or active 100, recovering 60, resolved 20. Confidence measures the strength of evidence. Actionability rewards incidents with one clear thing to check: a named channel 90, an interruption 85, a category 60, an atypical pattern 30.

• **Owner and first action \[Built\].** Each incident type maps to one of three roles: technical operations for channel rejections; merchant support for merchant interruptions, drops and rejections; the network monitoring analyst for category losses, surges and atypical patterns. The first action names the dates and the channel. The roles are descriptions from the team's initial plan, not SATIM job titles (D-029) \[To validate\].

• **Status follows recovery, not the alert \[Built\].** Each later day is checked against the reference frozen on the incident's first day: volume back to ≥ 80%, rejection within +5 points, channel z below 2, surge at most 150%. Two normal days in a row make it resolved. The reference is frozen so that a slowly degrading merchant cannot "recover" against its own degraded level.

• **Navigation \[Built; manager view Proposed\].** Overview → incident → merchant → records → explanation in four clicks. A manager's header showing open Critical incidents and those open longer than a set number of days is proposed (the number To validate with SATIM).

**C. Business justification**

• **A ranked list, not a wall of charts.** The analyst's first question is "what first?". Charts answer "what happened?", which comes second.

• **A strict rank.** Two incidents ranked "1" is not a decision. Strict order with stated tie-breaks makes the queue reproducible and auditable.

• **Suggested, not assigned.** The owner and action are suggestions: they remove the hand-off delay without taking the decision away from SATIM staff.

• **Relevance to SATIM:** SATIM serves banks, merchants and its own technical teams. The map separates the network view (technical team), the merchant view (support) and the governance view (manager).

**D. Scenario: a morning queue \[Illustrative, B1 bases\]**

| **Rank** | **Incident**                                     | **Impact** | **Urgency**     | **Confidence** | **Action.** | **Priority** | **Owner**            |
| -------- | ------------------------------------------------ | ---------- | --------------- | -------------- | ----------- | ------------ | -------------------- |
| 1        | Shared channel rejection, 4 merchants            | 100        | 100 (detected)  | 58 (z = 9)     | 90          | 90.1         | Technical operations |
| 2        | Interruption, merchant usual 120/day, 3 today    | 85         | 100             | 79             | 85          | 87.6         | Merchant support     |
| 3        | Grocery category 35% below expected, 3 merchants | 84.4       | 100             | 54             | 60          | 78.6         | Network analyst      |
| 4        | Rejection increase, named channel, 2 days        | 57         | 60 (recovering) | 85             | 85          | 67.6         | Merchant support     |
| 5        | Volume surge, 120 extra transactions             | 45         | 100             | 80             | 50          | 66.5         | Network analyst      |

**What each user does.** The analyst confirms rank 1 and the technical team checks authorization on that channel for that day. Merchant support calls the interrupted merchant: terminal down, connection lost, or a planned closure? The recovering rejection stays visible but drops below new incidents because its urgency is 60. The surge is checked last, for a known promotion. **Worked line for rank 1:** 0.40 × 100 + 0.25 × 100 + 0.20 × 58 + 0.15 × 90 = 40 + 25 + 11.6 + 13.5 = 90.1.

**E. Risks, limitations and reliability**

• **Automation bias:** operators may follow the rank blindly. Mitigation: every rank shows its four components and its reason; the platform suggests, people decide.

• **Wrong owner:** a merchant rejection may in fact be a bank-side issue. Mitigation: the owner is a suggestion; the role mapping is a setting (OWNERS) to align with SATIM teams in the pilot.

• **Not yet built:** the manager's escalation view. The "10-second" claim must still be tested with real operators \[Proposed test: a new user names the top incident, its owner and first step within 10 seconds\].

• **Daily data:** an incident appears in the next daily run, not in real time.

**B3 — Value case**

This section says **why** the platform matters to SATIM. The B sections that follow say **how** it is built. To keep the argument clean, six concepts are kept apart throughout the document:

| **Concept**                | **Question it answers**                | **Where it appears**                                       |
| -------------------------- | -------------------------------------- | ---------------------------------------------------------- |
| Business value proposition | Why does the platform matter to SATIM? | The four core values below                                 |
| Features                   | What does the platform actually do?    | "Mechanism" under each value; detail in B1, B2, B4         |
| Business benefits          | What positive outcome does it produce? | "Expected business outcome" under each value               |
| KPIs                       | How do we know it works?               | "KPIs" under each value; pilot gates in B3                 |
| Financial value / ROI      | How do benefits become money?          | Financial table at the end of this section; detail in B3   |
| Operational impact         | How does daily work at SATIM change?   | Operational table at the end of this section; detail in B2 |

**Value 1 — Protecting transaction value**

| **Definition**                | Reducing the value of card payments that fail, or never happen, while a payment problem stays unnoticed or unresolved.                                                                                                                                                                                                                                                 |
| ----------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Why it matters to SATIM**   | Every day a terminal, a channel or a gateway fails, payments are lost for merchants, cardholders and banks. E-payments grew 46% in 2025 to 939 bn DZD \[Published, GIE Monétique\], so the value at stake per incident-day keeps rising. SATIM is the only actor that sees failures across all banks.                                                                  |
| **Mechanism (features)**      | Daily detection of interruptions, activity drops and rejection increases; shared channel incidents that name the failing channel (E4); Critical ranking for problems that stop payments (B1); payments affected per incident and DZD at risk \[Proposed\]; recovery tracked against the level frozen at the start (E3).                                                |
| **Example \[Illustrative\]**  | A merchant usually makes 120 card payments for 600,000 DZD a day. Its terminal stops: 3 payments today. The next daily run shows 117 missing payments and **585,000 DZD at risk** for that day, ranked second, with merchant support as owner. If the problem had surfaced only through a complaint two days later, two more days of payments would have been at risk. |
| **KPIs**                      | Time to detect (first affected day to incident in the queue); incident duration for Critical types; DZD at risk on open Critical incidents \[Proposed\]; share of interruptions detected before any complaint \[Proposed\].                                                                                                                                            |
| **Expected business outcome** | Shorter payment disruptions, so more payments go through for merchants and banks.                                                                                                                                                                                                                                                                                      |
| **In one sentence**           | "Every day we find an interruption earlier is a day of payments that can still go through."                                                                                                                                                                                                                                                                            |

**Value 2 — Improving operational efficiency**

| **Definition**                | Doing SATIM's monitoring work with fewer analyst hours, fewer duplicate investigations and fewer hand-offs.                                                                                                                                                                                                                                                                                                              |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Why it matters to SATIM**   | Alert volume grows with the network. Without grouping and ranking, analyst time goes to duplicates and low-impact alerts, and incidents wait while teams work out who should act.                                                                                                                                                                                                                                        |
| **Mechanism (features)**      | Grouping related alerts into one shared incident (E4); one strict rank 1, 2, 3 (E3); a suggested owner and first action for every incident (B2); recovered incidents drop in urgency (60, then 20); explanations that show their numbers (B4).                                                                                                                                                                           |
| **Example \[Illustrative\]**  | Four merchants show rejection increases on the same channel on the same day. Instead of four alerts, the analyst sees **one** shared channel incident, owner technical operations, first step "check authorization and connectivity on that channel for that day". At 15 minutes per review \[Assumption\], that is one review instead of four: 45 minutes saved, and one request to the technical team instead of four. |
| **KPIs**                      | Alerts per incident (sum of anomaly_count ÷ incidents); time from detection to first action; analyst triage hours (time sheets); time to resolve (target −30%).                                                                                                                                                                                                                                                          |
| **Expected business outcome** | Analyst capacity freed for resolving incidents and for absorbing volume growth; faster handling of each incident.                                                                                                                                                                                                                                                                                                        |
| **In one sentence**           | "Our analysts review incidents, not alerts: one channel problem is one item, with one owner."                                                                                                                                                                                                                                                                                                                            |

**Value 3 — Protecting merchant relationships**

| **Definition**                | Keeping merchants confident that card acceptance works, by spotting their payment problems early and contacting them with clear and accurate information.                                                                                                                                                                      |
| ----------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Why it matters to SATIM**   | Merchant acceptance is what grows the network: web merchants reached 1,004 in mid-2026, up 55% \[Published\]. A merchant who learns about failures from its customers may push them back to cash. And wording matters: suggesting "fraud" to a merchant damages the relationship.                                              |
| **Mechanism (features)**      | Merchant-level incidents (interruption, drop, rejection increase) routed to merchant support with a first check (B2); plain explanations with numbers, "possible causes" and no fraud wording (B4); status showing when the merchant is recovering (E3); surges checked for a known business event before anyone is contacted. |
| **Example \[Illustrative\]**  | An online merchant's rejection rate rises from a usual 4% to 12% over two days, with most declines on one channel. Merchant support calls first: "We see more declined payments on that channel since Tuesday; our technical team is checking." The merchant hears it from SATIM, not from its customers.                      |
| **KPIs**                      | Incident-related merchant complaints per month (complaint log); share of merchant incidents contacted before a complaint \[Proposed\]; repeat incidents per merchant within 30 days \[Proposed\]; time from detection to merchant contact.                                                                                     |
| **Expected business outcome** | Fewer complaints, more trust in card acceptance, and a lower risk that merchants move customers back to cash.                                                                                                                                                                                                                  |
| **In one sentence**           | "We want to call the merchant before the merchant calls us."                                                                                                                                                                                                                                                                   |

**Value 4 — Supporting better decisions**

| **Definition**                | Giving each SATIM decision-maker what they need to decide what comes first, who acts and whether to escalate, with the evidence and its limits visible.                                                                                                                                                                    |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Why it matters to SATIM**   | Under pressure, priorities set without shared facts become inconsistent, and the loudest request wins. Management also needs measured evidence before investing in deployment.                                                                                                                                             |
| **Mechanism (features)**      | Impact estimate in payments and merchants (B1); a priority score with its four components shown (E3); suggested owner and first action (B2); explanation with confidence in words (B4); pilot KPIs and gates (B3). The platform suggests; people decide.                                                                   |
| **Example \[Illustrative\]**  | The morning queue ranks a shared channel incident first (priority 90.1, confidence medium) and a volume surge fifth (66.5). The manager sends technical operations to the channel first and leaves the surge for a promotion check. Because confidence is medium, the team checks channel logs before informing the banks. |
| **KPIs**                      | Share of the weekly top 10 confirmed by analysts (target ≥ 70%); false-alarm rate (target ≤ 30%); share of incidents with all seven explanation elements; share of suggested owners reassigned \[Proposed\].                                                                                                               |
| **Expected business outcome** | Consistent, explainable priorities every day, and a deployment decision taken on measured evidence.                                                                                                                                                                                                                        |
| **In one sentence**           | "The platform does not decide for SATIM; it shows what matters most, why, and how sure we are."                                                                                                                                                                                                                            |

**Summary: values, features, benefits and KPIs**

| **Core value**                   | **Main features**                                                                                                   | **Business benefits**                               | **Key KPIs**                                                      |
| -------------------------------- | ------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------- | ----------------------------------------------------------------- |
| 1\. Protecting transaction value | Detection of interruptions and drops; shared channel incidents; Critical ranking; payments affected and DZD at risk | Shorter disruptions; more payments go through       | Time to detect; Critical incident duration; DZD at risk           |
| 2\. Operational efficiency       | Grouping (E4); strict rank (E3); owner and first action; recovery status                                            | Fewer reviews and hand-offs; freed analyst capacity | Alerts per incident; detection to first action; time to resolve   |
| 3\. Merchant relationships       | Merchant incidents routed to support; plain explanations without fraud wording                                      | Fewer complaints; trust in card acceptance          | Complaints per month; proactive-contact share; repeat incidents   |
| 4\. Better decisions             | Impact estimate; visible priority components; confidence in words; pilot KPIs                                       | Consistent priorities; evidence-based investment    | Top-10 confirmed ≥ 70%; false alarms ≤ 30%; complete explanations |

**Financial value and operational impact by core value**

| **Core value**                   | **Financial value / ROI (from B3)**                                                                                                                            | **Operational impact**                                                                        |
| -------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------- |
| 1\. Protecting transaction value | Payments protected ≈ 36 M DZD a year \[Illustrative\], for merchants and banks: **outside the ROI**                                                            | Interruptions and channel failures appear in the next daily queue, with the payments at stake |
| 2\. Operational efficiency       | Analyst time 2.70 M + faster handling 0.51 M DZD a year \[Assumption\]: **in the ROI**                                                                         | Analysts work from one ranked list; every incident has an owner and a first step              |
| 3\. Merchant relationships       | Complaints avoided 0.85 M DZD a year \[Assumption\]: **in the ROI**. Card sales kept ≈ 18 M DZD a year per merchant retained \[Illustrative\]: outside the ROI | Merchant support contacts affected merchants with clear facts, before complaints              |
| 4\. Better decisions             | Not counted separately, to avoid double counting; it enables the pilot go/no-go on measured figures                                                            | The daily priority discussion starts from the ranked, explained queue                         |

In-ROI savings add up to 2.70 + 0.51 + 0.85 = **4.06 M DZD a year** \[Assumption\], giving a payback of about 2.5 years (B3). These are estimates until the pilot replaces them with SATIM data.

**B4 — Explanation standard**

**Spec question:** what wording makes an explanation trusted by a non-technical operator, and which terms are forbidden? In the product, B4 appears in the explanation text on every anomaly.

**A. Objective and business purpose**

B4 fixes how the platform speaks. An operator acts on an incident only if the explanation is plain, shows its numbers and never claims more than the data shows. A wrong word has a business cost: calling a merchant's unusual day "fraud" damages a relationship and is outside SATIM's operational remit; claiming a "root cause" that turns out wrong destroys trust in every later alert. B4's value is adoption: without trusted explanations, the B3 savings never materialise.

**B. Detailed explanation**

**1\. Seven elements in every explanation, and why**

| **Element**                            | **Why it is required**                                                            |
| -------------------------------------- | --------------------------------------------------------------------------------- |
| Merchant, category, period             | The operator must know what and when before anything else                         |
| Indicator                              | Says what was measured: payments, rejection rate, amount                          |
| Observed value against its usual level | The number that makes the claim checkable                                         |
| Main factor                            | The single fact that triggered the incident, e.g. one channel holds most declines |
| Context checked                        | What was ruled out: weekly pattern, holiday, network-wide dip                     |
| Who acts and the first step            | Turns understanding into action (B2)                                              |
| Confidence in words                    | Tells the operator how strong the evidence is                                     |

**2\. Forbidden words and their replacements**

| **Forbidden**                | **Why**                                                             | **Use instead**                     |
| ---------------------------- | ------------------------------------------------------------------- | ----------------------------------- |
| fraud, suspicious            | Operational anomalies only (spec rule); SATIM does not judge intent | unusual activity                    |
| "root cause is", "caused by" | Daily data shows co-occurrence, not cause                           | possible causes                     |
| simultaneous                 | Daily data shows the same day, not the same moment                  | on the same day                     |
| confirmed, proven            | Only a person confirms an incident                                  | likely + confidence level           |
| z-score, (S3), seed day      | Technical jargon a business operator cannot act on                  | far above usual; rejection increase |
| card numbers                 | Card data must never be exposed                                     | number of distinct cards            |

• **What is enforced today \[Built\]:** FORBIDDEN_WORDS (fraud, simultaneous, root cause is, caused by, confirmed) is checked before any file is written; a failed check stops the run with nothing written. Files with a masked_pan column are refused, and CARD_PATTERN blocks card-number patterns in outputs. Every incident carries evidence_observed, evidence_reference and reference_method.

• **Confidence in words \[Proposed\].** The confidence score (40 + 40 × strength of evidence + up to 15 for more days, with S5-only incidents capped at 40 and −20 for limited history) maps to: ≥ 70 high, 50–69 medium, below 50 low. It measures the strength of the evidence, not a probability that the incident is real, and the text says so.

**C. Business justification**

• **Forbidden words are enforced in code, not left to style:** one "fraud" in an output is a breach of the spec rule and of SATIM's position; a check that stops the run is the only reliable guard.

• **Numbers beside every claim:** "usual 120, today 3" lets the operator verify in seconds instead of trusting the model.

**D. Example: from today's text to the B4 standard**

**Today \[Built, reason text excerpt\]:** "Rank 1 of 17 in test: priority 78.43 = 0.40 x impact 59.2 + 0.25 x urgency 100 + 0.20 x confidence 85.0 + 0.15 x actionability 85. … Confidence: 100% deviation from the reference; 2 seed day(s)." Correct and auditable, but written for analysts.

**B4 explanation \[Proposed, Illustrative\]:** "On 3 November, merchant M07 (grocery) recorded 3 card payments, against a usual 120 a day. Payments almost stopped while other grocery merchants traded normally. No holiday that day. First step: merchant support should contact M07 to check whether the terminal or connection was down, or a closure was planned. Confidence: high." The operator understands what happened, why it matters and what to do, without a single technical term.

**How B1–B4 work together to create the platform's value**

Each section is necessary, and none is sufficient. The value of the platform comes from the chain they form: decision first, then measurement, then wording, then proof.

| **Step**                           | **Section** | **What happens**                                                                     | **Value created**                               |
| ---------------------------------- | ----------- | ------------------------------------------------------------------------------------ | ----------------------------------------------- |
| 1\. Design for the decision        | B2          | The queue is built around "what first, who acts"                                     | Less hesitation, no unowned incidents           |
| 2\. Decide what counts and how big | B1          | Categories, criticality and impact rank incidents by payments and merchants affected | Attention where a miss costs most               |
| 3\. Group and rank                 | E4, E3      | Shared incidents grouped; strict rank with status and recovery                       | Fewer items to review; recovered incidents drop |
| 4\. Say it so people act           | B4          | Plain explanation, owner, first step, confidence                                     | Trust, so operators actually use the queue      |
| 5\. Prove the value                | B3          | DZD at risk, KPIs, ROI against SATIM's real figures                                  | A go/no-go decision on evidence                 |

**End-to-end example \[Illustrative\]**

On one day, four merchants see declines climb on the same channel. **B1** classifies the shared channel rejection as Critical and gives it impact 100 (180 excess declines, 6 merchants with declines on the channel). **E3** ranks it first with priority 90.1 and, following **B2**, suggests technical operations as owner with the first step "check authorization and connectivity on that channel for that day". **B4** turns it into one plain paragraph with the observed and usual rejection rates and "Confidence: medium", because z = 9 gives a confidence score of 58. **B3** records 180 payments at risk, valued at each merchant's usual ticket, and counts the incident in the weekly top-10 confirmation rate. One alert replaces four, the right team acts first, and the outcome feeds the pilot's evidence.

**What breaks if one section is missing**

| **Without…** | **What goes wrong**                                                              |
| ------------ | -------------------------------------------------------------------------------- |
| B1           | Every alert looks equal: surges and outages compete for the same analyst time    |
| B2           | The queue exists but nobody owns the incidents; time is lost in hand-offs        |
| B3           | SATIM cannot decide whether to deploy, and thresholds have no cost logic         |
| B4           | Operators distrust or misread alerts; one "fraud" word creates reputational risk |
