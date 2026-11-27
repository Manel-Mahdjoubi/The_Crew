import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { useDashboard, useIncident, useIncidents, useMerchant, usePeriods } from "../api/hooks";
import type { DailyPoint, IncidentDetail as Detail, MerchantDay } from "../api/types";
import { TrendChart, type TrendPoint } from "../components/TrendChart";
import { EmailAlertPanel } from "../components/EmailAlert";
import { PriorityBreakdown } from "../components/incident";
import {
  CriticalityTag, Empty, ErrorState, Loading, Note, PageHeader, Panel, Provisional, SharedTag, SplitTag, Stat, StatusChip,
} from "../components/ui";
import {
  addDays, count, day, dayRange, decimal, indicatorLabel, indicatorValue, plainText, referenceLabel, signalLabel, signalsLabel,
  surgeKindLabel, typeLabel,
} from "../lib/format";

export default function IncidentDetail() {
  const { id = "" } = useParams();
  const incident = useIncident(id);

  if (incident.isLoading) return <Loading rows={8} label="Loading the incident" />;
  if (incident.error) {
    return (
      <>
        <BackLink />
        <ErrorState error={incident.error} onRetry={incident.refetch} what="incident" />
      </>
    );
  }
  if (!incident.data) return null;
  return <Body inc={incident.data} />;
}

function BackLink() {
  return (
    <Link to="/incidents" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] text-brand-ink hover:underline">
      <ArrowLeft aria-hidden className="size-4" /> Incident queue
    </Link>
  );
}

function Body({ inc }: { inc: Detail }) {
  const queue = useIncidents({ split: inc.split, limit: 1 });
  const shared = inc.scope === "shared";
  // A surge incident can group more-payment days and larger-amount days; name what this one actually holds.
  const title = surgeKindLabel(inc.incident_type, inc.members.map((m) => m.anomaly_type)) ?? typeLabel(inc.incident_type);

  return (
    <>
      <BackLink />
      <PageHeader
        title={<span className="flex flex-wrap items-center gap-x-3 gap-y-1">{title}<span className="num text-[1.125rem] font-normal text-muted">{inc.incident_id}</span></span>}
        lead={<span className="flex flex-wrap items-center gap-2">
          <StatusChip status={inc.status} />
          {shared && <SharedTag long />}
          <SplitTag split={inc.split} />
          <span className="num">{dayRange(inc.start_date, inc.end_date)} · {inc.days} {inc.days === 1 ? "day" : "days"}</span>
        </span>}>
        <div className="text-right">
          <p className="num text-[2rem] font-semibold leading-none text-ink">#{inc.priority_rank}</p>
          <p className="num mt-1 text-xs text-muted">
            of {queue.data?.total ?? "…"} in the {inc.split === "test" ? "evaluation period" : "history"} · priority {decimal(inc.priority_score, 2)}
          </p>
        </div>
      </PageHeader>

      {shared && (
        <div className="mb-5">
          <Note tone="shared">
            Possible shared incident. These {inc.merchant_count} merchants were flagged on the same day with shared evidence.
            Daily data shows that they happened on the same day, not at the same moment, and it does not establish a common cause.
          </Note>
        </div>
      )}

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1.35fr)_minmax(0,1fr)]">
        <div className="space-y-5">
          <Panel id="evidence" title="What was detected" aside={inc.evidence_scope === "channel_network" ? "Evidence across all merchants on the channel" : inc.evidence_scope === "category" ? "Evidence across the category" : "Evidence for the merchant"}>
            <p className="text-[0.9375rem] leading-relaxed text-ink">{plainText(inc.grouping_reason) || "n/a"}</p>
            <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
              <Stat label={indicatorLabel(inc.evidence_indicator)} value={indicatorValue(inc.evidence_indicator, inc.evidence_observed)} sub="observed" />
              <Stat label="Reference" value={indicatorValue(inc.evidence_indicator, inc.evidence_reference)} sub={referenceLabel(inc.reference_method)} />
              {inc.evidence_zscore !== null && <Stat label="z-score" value={decimal(inc.evidence_zscore, 1)} sub="vs previous 28 days" />}
              {shared && inc.evidence_scope === "channel_network" && (
                <Stat label="Merchants with declines" value={count(inc.affected_merchants_on_channel)} sub="on the channel; not all flagged" />
              )}
            </dl>
            <p className="num mt-4 border-t border-rule-soft pt-3 text-[0.8125rem] text-muted">
              {count(inc.anomaly_count)} flagged merchant-{inc.anomaly_count === 1 ? "day" : "days"} across {inc.merchant_count}{" "}
              {inc.merchant_count === 1 ? "merchant" : "merchants"}; found by {signalsLabel(inc.signals)}; categories {inc.categories ?? "n/a"}.
            </p>
            {inc.low_history === 1 && <div className="mt-4"><Note tone="caution">Limited history (fewer than 7 days) for at least one member: the evidence is less reliable.</Note></div>}
          </Panel>

          <Panel id="timeline" title="Timeline" aside="Shaded: incident days">
            <Timeline inc={inc} />
          </Panel>

          <Panel id="members" title="Flagged merchant-days" bodyClassName="p-0"
            aside="Members are days the model flagged. Criticality is the model's band, not the incident priority.">
            {inc.members.length === 0 ? <div className="p-4"><Empty title="No members" /></div> : (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[600px] text-left text-[0.8125rem]">
                  <thead className="border-b border-rule text-xs text-muted">
                    <tr>
                      <th scope="col" className="px-4 py-2.5 font-medium">Merchant</th>
                      <th scope="col" className="py-2.5 pr-3 font-medium">Date</th>
                      <th scope="col" className="py-2.5 pr-3 font-medium">Found by and role</th>
                      <th scope="col" className="py-2.5 pr-3 text-right font-medium">Score</th>
                      <th scope="col" className="py-2.5 pr-3 font-medium">Criticality</th>
                      <th scope="col" className="py-2.5 pr-4 text-right font-medium">Observed vs ref.</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule-soft">
                    {inc.members.map((m) => (
                      <tr key={`${m.merchant_id}-${m.date}`} className="hover:bg-ledger/60">
                        <td className="num px-4 py-2.5"><Link to={`/merchants/${m.merchant_id}`} className="text-ink hover:text-brand-ink hover:underline">{m.merchant_id}</Link>
                          <span className="block text-xs text-muted">{m.merchant_category ?? "n/a"}</span></td>
                        <td className="num whitespace-nowrap py-2.5 pr-3"><Link to={`/anomalies/${m.merchant_id}/${m.date}`} className="text-brand-ink hover:underline">{day(m.date)}</Link></td>
                        <td className="py-2.5 pr-3 text-ink-soft">{signalLabel(m.signal)}
                          <span className="block text-xs text-muted">{m.role === "seed" ? "Core day of the incident" : "Next to a core day (unusual overall)"}</span></td>
                        <td className="num py-2.5 pr-3 text-right">{decimal(m.anomaly_score, 1)}</td>
                        <td className="py-2.5 pr-3"><CriticalityTag value={m.criticality} /></td>
                        <td className="num whitespace-nowrap py-2.5 pr-4 text-right text-ink-soft">
                          {indicatorValue(m.indicator, m.observed_value)} <span className="text-muted">vs {indicatorValue(m.indicator, m.reference_value)}</span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        <div className="space-y-5">
          <Panel id="why" title="Why it is ranked here" aside={<>Weights <Provisional /></>}>
            <PriorityBreakdown incident={inc} />
            <p className="num mt-3 border-t border-rule-soft pt-3 text-[0.8125rem] text-ink">
              Priority <span className="font-semibold">{decimal(inc.priority_score, 2)}</span> = sum of the weighted components.
            </p>
            {inc.priority_reason && <p className="mt-2 text-[0.8125rem] leading-relaxed text-muted">{plainText(inc.priority_reason)}</p>}
          </Panel>

          <Panel id="action" title="Suggested first step" aside={<>Role <Provisional /></>}>
            <p className="text-[0.9375rem] leading-relaxed text-ink">{plainText(inc.suggested_action) || "n/a"}</p>
            <p className="mt-3 text-[0.8125rem] text-muted">
              Suggested owner: <span className="font-medium text-ink">{inc.suggested_owner ?? "n/a"}</span>. A descriptive role, not a confirmed SATIM team.
            </p>
          </Panel>

          <EmailAlertPanel inc={inc} />

          <Panel id="status" title="Status and recovery" aside={`As of ${day(inc.status_as_of)}`}>
            <div className="flex items-center gap-2"><StatusChip status={inc.status} /></div>
            <p className="mt-2 text-[0.8125rem] leading-relaxed text-ink">{plainText(inc.status_reason) || "n/a"}</p>
            <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3">
              <Stat label="Recovery checks" value={<span className="text-[0.9375rem]">{indicatorLabel(inc.recovery_indicator)}</span>} />
              <Stat label="Reference frozen at start" value={<span className="text-[0.9375rem]">{indicatorValue(inc.recovery_indicator, inc.frozen_reference)}</span>} />
            </dl>
            <p className="mt-3 text-xs leading-relaxed text-muted">
              Recovery compares the days after the incident with the reference frozen on {day(inc.start_date)}, so the incident cannot lower
              its own baseline. Two consecutive normal days are needed to call it resolved. Thresholds are provisional.
            </p>
          </Panel>

          <Panel id="estimate" title="Estimated size">
            <Stat label="Estimated affected transactions" value={inc.estimated_affected_transactions === null ? "n/a" : `≈ ${decimal(inc.estimated_affected_transactions, 1)}`}
              sub={inc.estimate_basis?.replaceAll("_", " ") ?? undefined} />
            <p className="mt-2 text-xs leading-relaxed text-muted">An approximate transaction count against the frozen reference. It is an estimate, not a financial loss.</p>
          </Panel>
        </div>
      </div>
    </>
  );
}

// --- timeline ---------------------------------------------------------------------------------

function Timeline({ inc }: { inc: Detail }) {
  const { options } = usePeriods();
  const first = options?.date_range.start_date ?? inc.start_date;
  const start = [addDays(inc.start_date, -14), first].sort()[1];
  const end = [addDays(inc.end_date, 7), inc.status_as_of].sort()[0];
  const merchantScope = inc.scope === "merchant";
  const indicator = inc.evidence_indicator ?? "transaction_count";

  const merchant = useMerchant(inc.merchant_ids, { start_date: start, end_date: end }, merchantScope);
  const network = useDashboard(
    inc.evidence_scope === "channel_network" ? { channel: inc.channels ?? undefined, start_date: start, end_date: end }
      : { category: inc.categories ?? undefined, start_date: start, end_date: end }, !merchantScope);

  const q = merchantScope ? merchant : network;
  if (q.isLoading) return <Loading rows={5} label="Loading the timeline" />;
  if (q.error) return <ErrorState error={q.error} onRetry={q.refetch} what="timeline" />;

  let data: TrendPoint[] = [];
  let valueLabel = "", referenceLabel: string | undefined, isRate = false;
  if (merchantScope && merchant.data) {
    const pick: Record<string, [keyof MerchantDay, keyof MerchantDay, string]> = {
      rejection_rate: ["rejection_rate", "hist_rejection_rate_28d", "Rejection rate"],
      total_amount: ["total_amount", "hist_mean_total_amount_28d", "Total amount"],
      transaction_count: ["transaction_count", "hist_mean_count_28d", "Transactions"],
    };
    const [v, r, label] = pick[indicator] ?? pick.transaction_count;
    isRate = v === "rejection_rate";
    valueLabel = `${label} (${inc.merchant_ids})`;
    referenceLabel = "28-day reference";
    data = merchant.data.daily.map((d) => ({ date: d.date, value: d[v] as number | null, reference: d[r] as number | null }));
  } else if (network.data) {
    const channel = inc.evidence_scope === "channel_network";
    isRate = channel;
    valueLabel = channel ? `Rejection rate, ${inc.channels}` : `Transactions, ${inc.categories}`;
    data = network.data.daily.map((d: DailyPoint) => ({ date: d.date, value: channel ? d.rejection_rate : d.transaction_count }));
  }

  const format = (v: number | null) => (v === null ? "n/a" : isRate ? `${(v * 100).toFixed(1)}%` : indicator === "total_amount" ? `${Math.round(v / 1000)}k` : String(Math.round(v)));
  return (
    <>
      <TrendChart data={data} valueLabel={valueLabel} referenceLabel={referenceLabel} format={format}
        highlight={{ start: inc.start_date, end: inc.end_date }}
        flatReference={!merchantScope ? inc.evidence_reference : inc.frozen_reference}
        flatReferenceLabel={!merchantScope ? "reference" : "frozen at start"} />
      <p className="mt-2 text-xs text-muted">
        {dayRange(start, end)}. {merchantScope
          ? "Black: the merchant's daily value. Teal: its rolling 28-day reference. Dashed: the reference frozen at the incident's start, used for recovery."
          : "Black: the daily value across all merchants. Dashed: the reference used as evidence."}
      </p>
    </>
  );
}
