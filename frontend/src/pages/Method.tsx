// "How it works": a guide for controllers. What each page gives, how the numbers are made, the words used,
// and the limits. Plain language only: internal codes (check codes, stage and decision numbers) never appear.
import { Activity, BookOpen, Radar, Store, TrendingUp, TriangleAlert, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { AlertChip } from "../components/AlertChip";
import { WEIGHTS } from "../components/incident";
import { PageHeader, Panel, Provisional, SharedTag, StatusChip } from "../components/ui";
import { signalLabel, typeLabel } from "../lib/format";

const SECTIONS = [
  ["summary", "In short"],
  ["pages", "What each page gives you"],
  ["steps", "How the numbers are made"],
  ["checks", "The five checks"],
  ["priority", "Priority and status"],
  ["forecast", "Look ahead: the forecast"],
  ["words", "Words you will see"],
  ["limits", "What it cannot tell you"],
] as const;

type SectionId = (typeof SECTIONS)[number][0];
const titleOf = (id: SectionId) => SECTIONS.find(([s]) => s === id)![1];

function Section({ id, children, aside }: { id: SectionId; children: ReactNode; aside?: ReactNode }) {
  return (
    <Panel id={id} title={titleOf(id)} aside={aside} className="scroll-mt-20 lg:scroll-mt-6">
      <div className="space-y-3 text-[0.9375rem] leading-relaxed text-ink-soft">{children}</div>
    </Panel>
  );
}

const PAGES: { to: string; name: string; icon: LucideIcon; use: string; points: ReactNode[] }[] = [
  {
    to: "/", name: "Overview", icon: Activity,
    use: "see how the whole network is doing and what needs attention first.",
    points: [
      "Network pulse: each day's payments, or the share that was declined, against the normal level of the previous 28 days, with incidents on their dates and public holidays marked.",
      "What needs attention first: the open incidents, most important first.",
      "At a glance: the evaluation period's main figures, compared with the period before it.",
      "Types of problems: how many incidents of each kind.",
      "Recent critical days, payment channels and merchant categories.",
    ],
  },
  {
    to: "/incidents", name: "Incidents", icon: TriangleAlert,
    use: "work through the problems in order: every incident, ranked by priority.",
    points: [
      "One row per incident. The arrow at the start of a row shows why it is ranked there and the first action to take.",
      <>Filter by status, type, merchant or dates. The <span className="font-medium text-ink">Possible shared</span> tab lists problems that hit several merchants on the same day.</>,
      "An incident's page shows what was detected, a timeline, the flagged days, the suggested first step, its status and its estimated size.",
    ],
  },
  {
    to: "/anomalies", name: "Anomalies", icon: Radar,
    use: "check single days: which merchant-days looked unusual, and why.",
    points: [
      "One row per merchant per day, with its score (0 to 100) and its criticality.",
      "Filter by merchant, category, the check that found it, type, criticality or dates.",
      "A day's page explains the change in plain words: what moved, the normal level it was compared with, and what to do next.",
    ],
  },
  {
    to: "/merchants", name: "Merchants", icon: Store,
    use: "look at one merchant in depth.",
    points: [
      "Payments, rejection rate and amounts for the chosen period, a daily chart with its normal level, and the channels used.",
      "Its next 7 days, its flagged days, its incidents and its individual payments. No card information is ever shown.",
    ],
  },
  {
    to: "/forecast", name: "Look ahead", icon: TrendingUp,
    use: "know what normal activity should look like over the next 7 days, and which merchants to watch.",
    points: [
      "Expected payments and value for the whole network, day by day, with likely ranges.",
      "Merchants to watch: one that has gone silent, an expected drop, or too little history to be sure.",
      "Every merchant's 7-day expectation, and how accurate the forecast has been on past days.",
    ],
  },
  {
    to: "/method", name: "How it works", icon: BookOpen,
    use: "understand what the desk shows, and what it cannot tell you (this page).",
    points: [],
  },
];

const STEPS: [string, ReactNode][] = [
  ["Daily figures",
    "Payments are added up per merchant and per day: how many, how many were declined, the amounts and the channels used. Card numbers are removed before anything else. Amounts have no currency because the data does not state one."],
  ["Each day is compared with the merchant's own past",
    "Five checks compare every merchant-day with the same merchant's earlier days, allowing for the day of the week and for public holidays (see the next section). Together they give a score from 0 to 100, and a day scoring 95 or more is flagged: 95 is where a check reaches its alert level. The score is not a probability."],
  ["Flagged days are grouped into incidents",
    <>Consecutive flagged days of one merchant, of the same kind, form one incident. When several merchants are flagged on the same day and one payment channel or one merchant category behaves unusually as a whole, they form a <SharedTag long />.</>],
  ["Incidents are ranked",
    "Each incident gets a priority from four parts: how big it is, how urgent, how strong the evidence is, and how clearly it points to where to look. Rank 1 comes first, and each period is ranked on its own."],
  ["Status is followed",
    "The days after an incident are compared with the normal level frozen when it started. The incident is then active, recovering or resolved."],
  ["The next 7 days are forecast",
    "Separately, the forecast learns each merchant's normal level and weekly rhythm from its normal days, and projects the coming week."],
];

// The production detector's five checks (D-039): the check's code (internal, shown by name only), a qualifier
// when one check has two parts, what it looks for, and the types it reports (values of the detector's output).
const CHECKS: [string, string, string, string[]][] = [
  ["S1", "", "Far fewer payments than the merchant usually has on that day of the week, on that day or over the last 3 days.", ["DROP_VOLUME"]],
  ["S2", "payments", "Far more payments than the merchant usually has on that day of the week.", ["ATYPICAL_SURGE"]],
  ["S2", "amounts", "Typical payment amounts far larger than usual. Only checked on days with at least 5 payments: a typical amount taken from 2 or 3 payments is not reliable.", ["SPIKE_AMOUNT"]],
  ["S3", "", "A much larger share of declined payments than usual, judged against that day's own number of payments.", ["SPIKE_DECLINED"]],
  ["S4", "", "No payment at all on a day when the merchant is normally active.", ["INTERRUPTION"]],
];

const PRIORITY_PARTS: Record<string, string> = {
  impact: "How big: the kind of problem, the estimated number of payments affected and how many merchants are involved.",
  urgency: "Comes from the status, so open incidents come first.",
  confidence: "How strong the evidence is. It never comes from the model's score.",
  actionability: "How precisely the evidence points to where to look, for example one named payment channel.",
};

const STATUSES: ["detected" | "active" | "recovering" | "resolved", string][] = [
  ["detected", "It started on the last day of the data, so no later day exists yet to judge it."],
  ["active", "No day since the incident is back to normal, even if the model no longer flags it."],
  ["recovering", "At least one normal day since, but not yet two in a row. Also used when there is no normal level to compare with (a new merchant): recovery cannot be checked yet."],
  ["resolved", "Two normal days in a row."],
];

const ALERTS: [string, string][] = [
  ["expected_peak", "The network should be busier than on 9 normal days out of 10."],
  ["possible_record", "The top of the 95% range is above the busiest day seen so far."],
  ["expected_drop", "A public holiday, or a forecast at 80% or less of the usual level."],
  ["inactive_at_origin", "No payment on the last day(s) of the data although the merchant is usually active. Check whether it is still interrupted: the forecast shows its normal level, not the outage."],
  ["low_history", "Fewer than 14 days of history: the forecast leans on similar merchants and its range is wider."],
  ["holiday_unmodelled", "A public holiday never seen before in the data: treat that day with care."],
  ["calendar_incomplete", "A date outside the checked holiday calendar: a holiday may be missing."],
];

const WORDS: [string, ReactNode][] = [
  ["Merchant-day", "One merchant on one day: the unit everything is measured in."],
  ["Normal level (reference)", "What a figure usually is for that merchant, or for the network, computed from earlier days only."],
  ["Flagged day (anomaly)", "A merchant-day with a score of 95 or more."],
  ["Score", "From 0 to 100: how unusual the day is for that merchant; 95 is where a check reaches its alert level. It is not a probability."],
  ["Criticality", <>The model's band for one flagged day (critical, high, medium, low), taken from its score <Provisional />.</>],
  ["Incident", "One problem: one or more flagged days grouped together."],
  ["Possible shared incident", "Several merchants affected on the same day with shared evidence, such as one payment channel. Daily data cannot show that they share a cause."],
  ["Priority and rank", "The order to handle incidents in. Ranks restart in each period."],
  ["Evaluation period and history", "The last weeks of the dataset, shown by default, and the earlier weeks. The checks take their normal levels and alert levels from the history without reading its labels; the labelled examples are used only to measure them."],
  ["Rejection rate", "Declined payments divided by all payments."],
  ["z-score", "How far a value is from its normal level, measured in its usual day-to-day variation. Around 3 or more is unusual."],
  ["80% and 95% range", "Where the forecast expects a day to fall 4 times out of 5, and 19 times out of 20."],
];

export default function Method() {
  return (
    <>
      <PageHeader title="How it works"
        lead="A guide for controllers: what each page tells you, how its numbers are made, and what they cannot tell you." />
      <div className="grid gap-6 lg:grid-cols-[11.5rem_minmax(0,1fr)]">
        <nav aria-label="On this page" className="hidden lg:block">
          <div className="sticky top-8">
            <p className="mb-2 text-xs font-medium text-muted">On this page</p>
            <ul className="space-y-0.5 border-l border-rule text-[0.8125rem]">
              {SECTIONS.map(([id, title]) => (
                <li key={id}>
                  <a href={`#${id}`} className="-ml-px block border-l-2 border-transparent py-1 pl-3 text-ink-soft hover:border-brand hover:text-ink">{title}</a>
                </li>
              ))}
            </ul>
          </div>
        </nav>

        <div className="min-w-0 space-y-5">
          <Section id="summary">
            <p className="text-ink">
              This desk watches the daily card payments of every monitored merchant and points out operational problems: a
              merchant that stops receiving payments, a sudden drop or surge, or a jump in declined payments. It shows where
              to look first. It does not say why a problem happened.
            </p>
            <ol className="grid gap-2 sm:grid-cols-2 xl:grid-cols-4">
              {["Daily figures for each merchant", "Unusual days are flagged", "Flagged days become incidents", "Incidents are ranked: what first"].map((s, i) => (
                <li key={s} className="flex items-center gap-2.5 rounded-md border border-rule bg-ledger px-3 py-2 text-[0.8125rem] text-ink">
                  <span className="num flex size-6 shrink-0 items-center justify-center rounded-full bg-brand text-xs font-semibold text-white">{i + 1}</span>
                  {s}
                </li>
              ))}
            </ol>
            <p>
              Alongside, <Link to="/forecast" className="font-medium text-brand-ink hover:underline">Look ahead</Link> shows
              what normal activity should look like over the next 7 days.
            </p>
            <p className="text-[0.875rem] text-muted">
              Everything comes from a historical dataset, one figure per merchant per day. Nothing is live: each status describes
              the last day of the data, shown at the bottom of the menu. Card numbers are never shown.
            </p>
          </Section>

          <Section id="pages">
            <div className="grid gap-3 md:grid-cols-2">
              {PAGES.map(({ to, name, icon: Icon, use, points }) => (
                <article key={to} className="rounded-md border border-rule p-4">
                  <h3 className="flex items-center gap-2 text-[0.9375rem] font-semibold text-ink">
                    <Icon aria-hidden className="size-4 text-brand" />
                    <Link to={to} className="hover:text-brand-ink hover:underline">{name}</Link>
                  </h3>
                  <p className="mt-1.5 text-[0.875rem] text-ink-soft"><span className="font-medium text-ink">Use it to </span>{use}</p>
                  {points.length > 0 && (
                    <ul className="mt-2 list-disc space-y-1 pl-5 text-[0.8125rem] leading-relaxed text-ink-soft marker:text-faint">
                      {points.map((p, i) => <li key={i}>{p}</li>)}
                    </ul>
                  )}
                </article>
              ))}
            </div>
          </Section>

          <Section id="steps">
            <ol className="space-y-4">
              {STEPS.map(([title, text], i) => (
                <li key={title} className="grid grid-cols-[2rem_minmax(0,1fr)] gap-3">
                  <span className="num flex size-7 items-center justify-center rounded-full border border-brand/40 bg-brand-soft text-[0.8125rem] font-semibold text-brand-ink">{i + 1}</span>
                  <div>
                    <p className="font-medium text-ink">{title}</p>
                    <p className="mt-0.5 text-[0.875rem]">{text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Section>

          <Section id="checks" aside="Each compares the day with the same merchant's earlier days">
            <div className="-mx-4 overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-[0.8125rem]">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-2 font-medium">Check</th>
                    <th scope="col" className="py-2 pr-4 font-medium">What it looks for</th>
                    <th scope="col" className="py-2 pr-4 font-medium">Shown as</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule-soft">
                  {CHECKS.map(([code, part, what, types]) => (
                    <tr key={`${code}-${part}`} className="align-top">
                      <td className="whitespace-nowrap px-4 py-2.5 font-medium text-ink">{signalLabel(code)}{part ? ` (${part})` : ""}</td>
                      <td className="py-2.5 pr-4">{what}</td>
                      <td className="py-2.5 pr-4 text-ink">{types.map(typeLabel).join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <ul className="list-disc space-y-1.5 pl-5 text-[0.875rem] marker:text-faint">
              <li><span className="font-medium text-ink">Normal level:</span> the merchant's own usual activity over the previous 28
                days, from earlier days only, so a day is judged only on what was known before it. The expected number of payments
                allows for the day of the week and, on a public holiday from the official calendar, for how much the whole network
                slowed down that day.</li>
              <li><span className="font-medium text-ink">Enough history first:</span> a merchant needs at least 7 days of its own
                history before any of its days can be flagged. Until then its days are shown for context, with no criticality.</li>
              <li><span className="font-medium text-ink">Alert level:</span> each check asks how unlikely the day is for that merchant.
                Its alert level, shown as a score of 95, is set on the first weeks of the history without using any label.</li>
              <li><span className="font-medium text-ink">Overall pattern:</span> a supplementary model that looks at several figures
                together is computed for context only. It never flags a day on its own; when it finds a flagged day unusual overall,
                this appears among the contributing factors. So the current checks raise no "{typeLabel("ATYPICAL_PATTERN")}" days,
                although the type stays available in the filters.</li>
            </ul>
          </Section>

          <Section id="priority" aside={<>Weights and thresholds <Provisional /></>}>
            <p className="font-medium text-ink">Priority: what to handle first</p>
            <dl className="space-y-2 text-[0.875rem]">
              {WEIGHTS.map(({ key, label, weight }) => (
                <div key={key} className="grid gap-x-3 sm:grid-cols-[9.5rem_minmax(0,1fr)]">
                  <dt className="font-medium text-ink">{label} <span className="num font-normal text-muted">× {weight.toFixed(2)}</span></dt>
                  <dd>{PRIORITY_PARTS[key]}</dd>
                </div>
              ))}
            </dl>
            <p className="text-[0.875rem]">
              The priority is the sum of the weighted parts, from 0 to 100. Criticality is different: it describes one flagged
              day, from its score, while priority ranks whole incidents.
            </p>

            <p className="pt-2 font-medium text-ink">Status: is it over?</p>
            <dl className="space-y-2 text-[0.875rem]">
              {STATUSES.map(([status, text]) => (
                <div key={status} className="grid items-start gap-x-3 gap-y-1 sm:grid-cols-[9.5rem_minmax(0,1fr)]">
                  <dt><StatusChip status={status} /></dt>
                  <dd>{text}</dd>
                </div>
              ))}
            </dl>
            <p className="text-[0.875rem]">
              "Normal" is judged against the level frozen when the incident started, so a long problem cannot lower its own
              baseline.
            </p>
            <ul className="list-disc space-y-1.5 pl-5 text-[0.875rem] marker:text-faint">
              <li><span className="font-medium text-ink">Estimated affected transactions:</span> an approximate count of payments missing,
                or extra, against the normal level. It is not a financial loss and not a count of customers.</li>
              <li><span className="font-medium text-ink">Suggested owner and first step:</span> a descriptive role, not a confirmed SATIM
                team, and a first check to make, never a diagnosis.</li>
            </ul>
          </Section>

          <Section id="forecast">
            <p>
              For every merchant and for the whole network, <Link to="/forecast" className="font-medium text-brand-ink hover:underline">Look ahead</Link> gives
              the payments and value expected on each of the next 7 days <span className="font-medium text-ink">if no operational problem
              happens</span>. It is the normal level to compare the coming days with, not a promise.
            </p>
            <ul className="list-disc space-y-1.5 pl-5 text-[0.875rem] marker:text-faint">
              <li><span className="font-medium text-ink">How:</span> it learns each merchant's usual level from its normal days, leaving
                unusual days out, then applies the network's weekly rhythm and the effect of past public holidays. A new merchant starts
                close to similar merchants.</li>
              <li><span className="font-medium text-ink">Ranges:</span> each day has an 80% range (about 4 days in 5 should fall inside)
                and a wider 95% range. A day outside the 95% range is worth a look.</li>
              <li><span className="font-medium text-ink">Accuracy:</span> before use, the forecast was replayed on many past days, each time
                using only the days before. The measured error, how often the ranges held, and the machine-learning alternative
                tested on the same days are shown under "How accurate is this?" on the Look ahead page.</li>
            </ul>
            <p className="pt-1 font-medium text-ink">Alerts</p>
            <dl className="space-y-2 text-[0.875rem]">
              {ALERTS.map(([code, text]) => (
                <div key={code} className="grid items-start gap-x-3 gap-y-1 sm:grid-cols-[9.5rem_minmax(0,1fr)]">
                  <dt><AlertChip code={code} /></dt>
                  <dd>{text}</dd>
                </div>
              ))}
            </dl>
            <p className="text-[0.875rem] text-muted">
              Limits: the holiday effect is measured on very few past holidays, network ranges are slightly narrow, and the forecast
              does not predict that an ongoing interruption continues (the "Inactive now" alert covers that).
            </p>
          </Section>

          <Section id="words">
            <dl className="grid gap-x-8 gap-y-3 md:grid-cols-2">
              {WORDS.map(([word, text]) => (
                <div key={word}>
                  <dt className="text-[0.875rem] font-medium text-ink">{word}</dt>
                  <dd className="text-[0.875rem]">{text}</dd>
                </div>
              ))}
            </dl>
          </Section>

          <Section id="limits">
            <ul className="list-disc space-y-1.5 pl-5 text-[0.875rem] marker:text-faint">
              <li>The data is daily: nothing here is real-time, and it cannot show the time of day something started.</li>
              <li>It shows where to look, not why something happened. A shared incident is a possible link, not a confirmed common cause.</li>
              <li>Only flagged days can form an incident: a problem the checks miss does not appear as an incident.</li>
              <li>The checks find interruptions and rejection increases more reliably than mild or gradual drops in activity.</li>
              <li>There is no separate labelled test set: all the labelled examples fall in one week, which is also where the checks
                were measured. Their measured accuracy is indicative, not a guarantee for new periods.</li>
              <li>On a public holiday the expected activity is lowered by the network-wide dip, so a genuine outage on that same day
                can be partly hidden by the adjustment.</li>
              <li>Weights, thresholds, criticality bands and owner roles are starting values, not yet confirmed by SATIM.</li>
              <li>The network pulse's 28-day line is computed in the browser from the API's daily totals.</li>
            </ul>
            <p>
              Where to start: the <Link to="/" className="font-medium text-brand-ink hover:underline">Overview</Link>, then the{" "}
              <Link to="/incidents" className="font-medium text-brand-ink hover:underline">Incident queue</Link>.
            </p>
          </Section>
        </div>
      </div>
    </>
  );
}
