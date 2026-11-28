import { Link } from "react-router";
import { useAnomalies, useDashboard, useIncidents, usePeriods } from "../api/hooks";
import type { Dashboard } from "../api/types";
import { NetworkPulse, type PulseMeasure } from "../components/NetworkPulse";
import { ProblemTypes } from "../components/ProblemTypes";
import { DataPeriodBadge } from "../components/Shell";
import { ChannelField, Segmented, useChannelFilter, useUrlState } from "../components/controls";
import { QueueItem } from "../components/incident";
import { CriticalityTag, Empty, ErrorState, Loading, Note, PageHeader, Panel, ShareBar, Stat, isOpen } from "../components/ui";
import { amount, count, dayRange, decimal, pct, signedPct, signedPoints, typeLabel, day } from "../lib/format";

export default function Overview() {
  const { test, train, options, isLoading: periodsLoading, error: periodsError, refetch } = usePeriods();
  const { get, set } = useUrlState();
  const measure: PulseMeasure = get("pulse") === "rejection" ? "rejection" : "transactions";
  // The channel filter scopes the activity figures. Incidents and flagged days are per merchant-day,
  // across all channels, so they are never filtered by channel.
  const { channel, channels, setChannel } = useChannelFilter();
  const only = channel || undefined;
  const all = useDashboard({ channel: only }, Boolean(test));
  const evaluation = useDashboard({ start_date: test?.start_date, end_date: test?.end_date }, Boolean(test));
  const scoped = useDashboard({ start_date: test?.start_date, end_date: test?.end_date, channel: only }, Boolean(test));
  const where = channel ? ` on ${channel}` : "";
  const incidents = useIncidents({ split: "all", limit: 1000 });
  const flagged = useAnomalies({ split: "test", is_anomaly: "1", limit: 1 });
  const critical = useAnomalies({ split: "test", criticality: "critical", sort_by: "date", order: "desc", limit: 6 });

  if (periodsError) return <ErrorState error={periodsError} onRetry={refetch} what="dataset information" />;

  const testIncidents = (incidents.data?.items ?? []).filter((i) => i.split === "test");
  const open = testIncidents.filter((i) => isOpen(i.status)).sort((a, b) => a.priority_rank - b.priority_rank);

  return (
    <>
      <PageHeader title="Network overview"
        lead={test ? <>Evaluation period {dayRange(test.start_date, test.end_date)}. What needs attention first, and why.</> : "Loading the dataset period…"}>
        <DataPeriodBadge className="text-right" />
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-end gap-x-4 gap-y-2">
        <ChannelField value={channel} onChange={setChannel} channels={channels} />
        <p className="max-w-2xl pb-1.5 text-xs text-muted">
          {channel
            ? <>Showing <span className="font-medium text-ink">{channel}</span> only in the pulse, the indicators and the category breakdown. Incidents and flagged days still cover all channels: the model scores each merchant-day as a whole.</>
            : "Filters the pulse, the indicators and the category breakdown. Incidents and flagged days always cover all channels."}
        </p>
      </div>

      <Panel id="pulse" title="Network pulse" className="mb-5"
        aside={train && test ? `${day(train.start_date)} – ${day(test.end_date)}, every day of the dataset` : undefined}>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <Segmented label="What the network pulse shows" value={measure}
            onChange={(v) => set({ pulse: v === "rejection" ? v : undefined }, false)}
            options={[{ value: "transactions", label: "Transactions" }, { value: "rejection", label: "Rejection rate" }]} />
          <p className="text-xs text-muted">
            {measure === "rejection"
              ? `Share of payments declined each day${where}, across all merchants, against the previous 28 days.`
              : `Payments each day${where}, across all merchants, against the average of the previous 28 days.`}
          </p>
        </div>
        {periodsLoading || all.isLoading || incidents.isLoading ? <Loading rows={5} label="Loading the network pulse" />
          : all.error ? <ErrorState error={all.error} onRetry={all.refetch} what="network activity" />
          : all.data && test ? (
            <NetworkPulse daily={all.data.daily} incidents={incidents.data?.items ?? []} test={test}
              measure={measure} holidays={options?.holidays ?? []} channel={only} />
          ) : null}
        {incidents.error && <div className="mt-3"><ErrorState error={incidents.error} onRetry={incidents.refetch} what="incident data" /></div>}
      </Panel>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <Panel id="queue" title="What needs attention first" bodyClassName="p-0"
          aside={incidents.data ? `${open.length} open of ${testIncidents.length} incidents in the evaluation period` : undefined}>
          {incidents.isLoading ? <div className="p-4"><Loading /></div>
            : incidents.error ? <div className="p-4"><ErrorState error={incidents.error} onRetry={incidents.refetch} what="incident queue" /></div>
            : testIncidents.length === 0 ? (
              <div className="p-4"><Empty title="No incident data for the evaluation period">
                The API returned no incidents. If the pipeline has not produced them yet, run: python backend/pipeline.py
              </Empty></div>
            )
            : open.length === 0 ? <div className="p-4"><Empty title="No open incidents">Every incident in the evaluation period is resolved.</Empty></div>
            : (
              <>
                <ol className="divide-y divide-rule-soft" aria-label="Open incidents by priority">
                  {open.slice(0, 6).map((i) => <QueueItem key={i.incident_id} incident={i} />)}
                </ol>
                <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule-soft px-4 py-3 text-[0.8125rem]">
                  <span className="text-muted">Most important first: size, urgency, strength of evidence and how clearly it points to where to look. Weights are provisional.</span>
                  <Link to="/incidents" className="font-medium text-brand-ink hover:underline">Open the full queue</Link>
                </div>
              </>
            )}
        </Panel>

        <div className="space-y-5">
          <Panel id="kpis" title="Evaluation period at a glance"
            aside={[channel, scoped.data?.previous_period ? `Change vs ${dayRange(scoped.data.previous_period.period.start_date, scoped.data.previous_period.period.end_date)}` : ""].filter(Boolean).join(" · ") || undefined}>
            {scoped.isLoading ? <Loading rows={6} />
              : scoped.error ? <ErrorState error={scoped.error} onRetry={scoped.refetch} what="network indicators" />
              : scoped.data ? (
                <Kpis data={scoped.data} flagged={flagged.data?.total} open={incidents.data ? open.length : undefined} allChannelsNote={Boolean(channel)} />
              ) : null}
          </Panel>

          <Panel id="types" title="Types of problems" aside="Evaluation period, by incident">
            {incidents.isLoading ? <Loading rows={5} label="Loading the incident types" />
              : incidents.error ? <ErrorState error={incidents.error} onRetry={incidents.refetch} what="incident types" />
              : <ProblemTypes incidents={testIncidents} />}
          </Panel>
        </div>
      </div>

      <div className="mt-5 grid gap-5 lg:grid-cols-3">
        <Panel id="critical" title="Recent critical anomalies" bodyClassName="p-0"
          aside={<Link to="/anomalies?criticality=critical" className="text-brand-ink hover:underline">All anomalies</Link>}>
          {critical.isLoading ? <div className="p-4"><Loading /></div>
            : critical.error ? <div className="p-4"><ErrorState error={critical.error} onRetry={critical.refetch} what="anomalies" /></div>
            : !critical.data?.items.length ? <div className="p-4"><Empty title="No critical anomalies in the evaluation period" /></div>
            : (
              <ul className="divide-y divide-rule-soft">
                {critical.data.items.map((a) => (
                  <li key={`${a.merchant_id}-${a.date}`}>
                    <Link to={`/anomalies/${a.merchant_id}/${a.date}`} className="flex items-start justify-between gap-3 px-4 py-2.5 hover:bg-ledger">
                      <span className="min-w-0">
                        <span className="block font-medium text-ink">{typeLabel(a.anomaly_type)}</span>
                        <span className="num block truncate text-xs text-muted">{a.merchant_id} · {day(a.date)}</span>
                      </span>
                      <span className="flex shrink-0 items-center gap-2">
                        <span className="num text-xs text-muted">{decimal(a.anomaly_score, 0)}</span>
                        <CriticalityTag value={a.criticality} />
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          <p className="border-t border-rule-soft px-4 py-2.5 text-xs text-muted">
            Criticality is the model's band for one merchant-day, not an incident priority.
          </p>
        </Panel>

        <Panel id="channels" title="Payment channels" aside="Share of transactions · rejection rate">
          {evaluation.data ? <Breakdown selected={channel} rows={evaluation.data.by_channel.map((c) => ({ label: c.payment_channel, share: c.share, rate: c.rejection_rate, n: c.transaction_count }))} />
            : evaluation.error ? <ErrorState error={evaluation.error} /> : <Loading />}
        </Panel>

        <Panel id="categories" title="Merchant categories" aside={channel ? `${channel} only · share · rejection rate` : "Share of transactions · rejection rate"}>
          {scoped.data ? <Breakdown rows={scoped.data.by_category.map((c) => ({ label: c.merchant_category, share: c.share, rate: c.rejection_rate, n: c.transaction_count }))} />
            : scoped.error ? <ErrorState error={scoped.error} /> : <Loading />}
          {scoped.data && (
            <div className="mt-4 border-t border-rule-soft pt-3">
              <h3 className="mb-2 text-xs text-muted">Transaction status</h3>
              <ul className="num flex flex-wrap gap-x-4 gap-y-1 text-[0.8125rem]">
                {scoped.data.by_status.map((s) => (
                  <li key={s.transaction_status}><span className="text-muted">{s.transaction_status}</span> {pct(s.share)}</li>
                ))}
              </ul>
            </div>
          )}
        </Panel>
      </div>

      <div className="mt-5">
        <Note>
          Daily aggregates from a historical dataset. Nothing here is live: statuses describe the last day of the
          evaluation period. A shared incident is a possible correlation, not a confirmed cause.{" "}
          <Link to="/method" className="font-medium underline">How it works</Link>
        </Note>
      </div>
    </>
  );
}

function Kpis({ data, flagged, open, allChannelsNote = false }: {
  data: Dashboard; flagged?: number; open?: number;
  /** A channel filter is on: say that the flagged days and incidents still cover all channels. */
  allChannelsNote?: boolean;
}) {
  const k = data.kpis;
  const c = data.previous_period?.changes ?? {};
  const accepted = data.by_status.find((s) => s.transaction_status === "Accepted");
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-5">
      <Stat label="Transactions" value={count(k.transaction_count)}
        sub={c.transaction_count ? `${signedPct(c.transaction_count.change_pct)} vs previous` : undefined} />
      <Stat label="Rejection rate" value={pct(k.rejection_rate, 2)}
        sub={c.rejection_rate ? `${signedPoints(c.rejection_rate.difference_points)} vs previous` : undefined} />
      <Stat label="Accepted share" value={pct(accepted?.share ?? null)} sub={`${count(k.accepted_count)} accepted`} />
      <Stat label="Total amount" value={amount(k.total_amount)}
        sub={c.total_amount ? `${signedPct(c.total_amount.change_pct)} vs previous` : "currency not stated in the data"} />
      <Stat label="Flagged merchant-days" value={flagged === undefined ? "…" : count(flagged)}
        sub={allChannelsNote ? "all channels · model score ≥ 95" : "model anomalies (score ≥ 95)"} />
      <Stat label="Open incidents" value={open === undefined ? "…" : count(open)}
        sub={allChannelsNote ? "all channels · detected, active or recovering" : "detected, active or recovering"} />
      <Stat label="Active merchants" value={`${count(k.active_merchants)} / ${count(k.monitored_merchants)}`}
        sub={`${count(k.zero_activity_merchant_days)} merchant-days without activity`} />
      <Stat label="Days" value={count(k.days)} sub={`${count(k.merchant_days)} merchant-days`} />
    </dl>
  );
}

function Breakdown({ rows, selected }: { rows: { label: string; share: number; rate: number | null; n: number }[]; selected?: string }) {
  return (
    <ul className="space-y-3">
      {rows.map((r) => (
        <li key={r.label} aria-current={r.label === selected ? "true" : undefined}>
          <div className="mb-1 flex items-baseline justify-between gap-3 text-[0.8125rem]">
            <span className={r.label === selected ? "truncate font-semibold text-ink" : "truncate text-ink"}>
              {r.label}{r.label === selected && <span className="ml-1.5 text-2xs font-medium text-brand-ink">selected</span>}
            </span>
            <span className="num shrink-0 text-muted">{pct(r.share)} · <span className="text-ink">{pct(r.rate)}</span></span>
          </div>
          <ShareBar value={r.share} />
        </li>
      ))}
    </ul>
  );
}
