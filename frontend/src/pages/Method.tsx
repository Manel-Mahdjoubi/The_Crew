import type { ReactNode } from "react";
import { Link } from "react-router";
import { PageHeader, Provisional } from "../components/ui";

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="border-t border-rule py-6 first:border-t-0 first:pt-0">
      <h2 className="mb-2 text-[1.0625rem] font-semibold text-ink">{title}</h2>
      <div className="max-w-[68ch] space-y-3 text-[0.9375rem] leading-relaxed text-ink-soft">{children}</div>
    </section>
  );
}

export default function Method() {
  return (
    <>
      <PageHeader title="How it works"
        lead="What the desk shows, where each number comes from, and what it cannot tell you." />
      <div className="rounded-md border border-rule bg-panel p-6 lg:p-8">
        <Section title="The data">
          <p>
            Every figure comes from a historical dataset of merchant card payments, aggregated per merchant and per day. Nothing is live:
            the last day in the data is shown in the header, and each status describes that day.
          </p>
          <p>
            The dataset has two periods. The <strong className="font-medium text-ink">history</strong> (training period) is where the
            detection model takes its normal levels and alert thresholds from, without reading the labels; its labelled examples are used
            only to measure the model afterwards. The <strong className="font-medium text-ink">evaluation
            period</strong> follows it and has no labels; it is the default view everywhere. Rankings and statuses are computed separately
            for each period, so history never uses later data.
          </p>
          <p>Card numbers are never shown. Amounts are shown without a currency because the data does not state one.</p>
        </Section>

        <Section title="Detection: one score per merchant-day">
          <p>
            For every merchant and every day, the model compares the day with that merchant's own reference level: its usual activity
            over the previous 28 days, never including the day itself or anything later. The expected number of payments is adjusted for
            the day of the week and, on a public holiday from the official calendar, for how much the whole network slowed down that day.
          </p>
          <p>
            Four checks look for the signals the challenge requires: a sudden drop in activity (S1), an unusual surge in payments or in
            payment amounts (S2), a rise in rejected payments (S3) and a day without any activity (S4). Each check asks how unlikely the
            day is for this merchant. The amount check is only made on days with at least 5 payments, because a typical amount computed
            from 2 or 3 payments is not reliable. A merchant needs at least 7 days of its own history before it can be flagged; until
            then it is shown for context only.
          </p>
          <p>
            The result is a score from 0 to 100. A score of 95 or more flags the day: 95 is where a check crosses its alert level, set
            on the first part of the history without using any label. The score is not a probability. Each flagged day shows the
            indicator that moved, its observed value, the reference it was compared with and a short explanation. Criticality bands
            (critical, high, medium, low) are derived from the score <Provisional /> until the business taxonomy is written.
          </p>
          <p>
            A supplementary multivariate model (an Isolation Forest) is computed for context only: it never flags a day on its own, and
            when it finds a flagged day unusual overall this is noted among the contributing factors. The current model therefore raises
            no S5 ("atypical overall") alerts; S5 remains a recognised type in filters and incidents.
          </p>
        </Section>

        <Section title="Incidents: grouping flagged days (E4)">
          <p>
            Flagged days are grouped into incidents. A single-merchant incident is one merchant's run of consecutive flagged days of the
            same kind. A <strong className="font-medium text-ink">possible shared incident</strong> groups several merchants only when a
            shared dimension is unusual as a whole: for example, at least three merchants with rejection increases on one day, most of their
            declines on one payment channel, and that channel's rejection rate far above its own previous 28 days.
          </p>
          <p>
            Grouping shows that events happened on the same day with shared evidence. Because the data is daily, it cannot show that they
            happened at the same moment, and it does not establish a common cause. Days that only share a date are never grouped.
          </p>
          <p>
            Some figures are context, not proof. "Merchants with declines on the channel" counts every merchant with at least one declined
            payment on that channel that day, flagged or not. The grouping thresholds are <Provisional />, chosen on the history period only.
          </p>
        </Section>

        <Section title="Priority and status: what first (E3)">
          <p>
            Each incident gets four scores from 0 to 100, combined with fixed weights <Provisional />:
            impact 0.40, urgency 0.25, confidence 0.20 and actionability 0.15. Impact reflects the kind of incident, its estimated size and
            how many merchants are involved. Urgency comes from the status. Confidence comes from the strength of the evidence, never from
            the model's score. Actionability reflects how precisely the evidence points to where to look.
          </p>
          <p>
            The estimated affected transactions are an approximate count against a reference, for example the transactions missing during
            an interruption. They are an estimate, not a financial loss and not a customer count.
          </p>
          <p>
            Status is judged on the days after the incident, against a reference frozen at the incident's start so the incident cannot
            lower its own baseline. Two consecutive normal days are needed for <em>resolved</em>; at least one gives <em>recovering</em>; none
            keeps it <em>active</em>, even when the model no longer flags it. When no reference exists, for example for a new merchant, the
            status stays <em>recovering</em> and says that recovery cannot be verified. These thresholds are <Provisional />.
          </p>
          <p>
            The suggested owner is a descriptive role <Provisional />, not a confirmed SATIM team, and the suggested action is a first check,
            never a diagnosis.
          </p>
        </Section>

        <Section title="Limitations">
          <ul className="list-disc space-y-1.5 pl-5">
            <li>The data is daily: nothing here is minute-level or real-time.</li>
            <li>Only days the model flags can form an incident; a problem the model misses is not shown as an incident.</li>
            <li>
              There is no separate labelled test set: all labelled examples fall in one week, which is also where the model was
              checked. Its measured accuracy is indicative, not a guarantee for new periods.
            </li>
            <li>
              On a public holiday the expected activity is lowered by the network-wide dip, so a genuine outage on that same day can be
              partly hidden by the adjustment.
            </li>
            <li>Weights, thresholds, criticality bands and roles are starting values, not validated against confirmed incidents.</li>
            <li>The network reference line in the overview is the mean of the previous 28 days' network totals, computed in the browser from the API's daily figures.</li>
          </ul>
          <p>
            Start from the <Link to="/" className="font-medium text-teal underline">overview</Link> or the{" "}
            <Link to="/incidents" className="font-medium text-teal underline">incident queue</Link>.
          </p>
        </Section>
      </div>
    </>
  );
}
