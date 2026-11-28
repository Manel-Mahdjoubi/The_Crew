import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { useAnomalies, useIncidents, useMerchant, usePeriods, useTransactions } from "../api/hooks";
import { MerchantForecast } from "../components/MerchantForecast";
import { TrendChart } from "../components/TrendChart";
import { ChannelField, Pager, Segmented, Select, useChannelFilter, useUrlState } from "../components/controls";
import { CriticalityTag, Dates, Empty, ErrorState, Loading, Note, PageHeader, Panel, SharedTag, ShareBar, Stat, StatusChip } from "../components/ui";
import { amount, count, day, dayRange, decimal, indicatorValue, pct, signalLabel, typeLabel } from "../lib/format";
import { usePeriodRange } from "./Merchants";

const TX_PAGE = 25;

export default function MerchantDetail() {
  const { id = "" } = useParams();
  const { get, set } = useUrlState();
  const period = get("period", "test");
  const tab = get("tab", "anomalies");
  const range = usePeriodRange(period);
  const periods = usePeriods();
  const { channel, channels, setChannel } = useChannelFilter();
  const only = channel || undefined;
  const detail = useMerchant(id, { start_date: range?.start_date, end_date: range?.end_date, channel: only }, Boolean(range));
  // Every channel, for the channel breakdown (the same request as `detail` when no channel is selected).
  const overall = useMerchant(id, { start_date: range?.start_date, end_date: range?.end_date }, Boolean(range));

  return (
    <>
      <Link to="/merchants" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] text-brand-ink hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Merchants
      </Link>
      {periods.error ? <ErrorState error={periods.error} onRetry={periods.refetch} what="dataset information" />
        : detail.error ? <ErrorState error={detail.error} onRetry={detail.refetch} what="merchant" />
        : !detail.data || !range ? <Loading rows={8} label="Loading the merchant" />
        : (() => {
          const m = detail.data.merchant;
          const daily = detail.data.daily;
          return (
            <>
              <PageHeader title={<span className="num">{m.merchant_id}</span>}
                lead={<>{m.merchant_category} · monitored since {day(m.first_seen_date)}{m.has_training_history ? "" : " · new merchant, limited history"}</>}>
                <div className="flex flex-wrap items-end gap-3">
                  <ChannelField value={channel} onChange={setChannel} channels={channels} />
                  <Segmented label="Period" value={period} onChange={(v) => set({ period: v === "test" ? undefined : v })}
                    options={[{ value: "test", label: "Evaluation period" }, { value: "train", label: "History" }, { value: "all", label: "Both" }]} />
                </div>
              </PageHeader>

              <Panel className="mb-5" title={`Activity, ${dayRange(range.start_date, range.end_date)}${channel ? ` · ${channel} only` : ""}`}>
                <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3 lg:grid-cols-6">
                  <Stat label="Transactions" value={count(m.transaction_count)} sub={`${decimal(m.avg_daily_transactions, 1)} per day`} />
                  <Stat label="Rejection rate" value={pct(m.rejection_rate, 2)} sub={`${count(m.declined_count)} declined`} />
                  <Stat label="Total amount" value={amount(m.total_amount)} sub="currency not stated" />
                  <Stat label="Accepted amount" value={amount(m.accepted_amount)} />
                  <Stat label="Days without activity" value={count(m.zero_activity_days)} sub={`of ${count(m.monitored_days)} days`} />
                  <Stat label="Last activity" value={<span className="text-[1rem]">{day(m.last_activity_date)}</span>} />
                </dl>
              </Panel>

              <div className="mb-5 grid gap-5 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
                <Panel title={channel ? `Daily transactions on ${channel}` : "Daily transactions"}
                  aside={channel ? "28-day reference hidden: it covers all channels" : "Teal: 28-day reference (past days only)"}>
                  <TrendChart data={daily.map((d) => ({ date: d.date, value: d.transaction_count, reference: d.hist_mean_count_28d }))}
                    valueLabel="Transactions" referenceLabel={channel ? undefined : "28-day reference"} format={(v) => (v === null ? "n/a" : String(Math.round(v)))} />
                  <p className="mt-2 text-xs text-muted">{detail.data.references_note}</p>
                </Panel>
                <Panel title="Payment channels">
                  <ul className="space-y-3">
                    {(overall.data ?? detail.data).by_channel.map((c) => (
                      <li key={c.payment_channel} aria-current={c.payment_channel === channel ? "true" : undefined}>
                        <div className="mb-1 flex justify-between gap-3 text-[0.8125rem]">
                          <span className={c.payment_channel === channel ? "truncate font-semibold" : "truncate"}>
                            {c.payment_channel}{c.payment_channel === channel && <span className="ml-1.5 text-2xs font-medium text-brand-ink">selected</span>}
                          </span>
                          <span className="num shrink-0 text-muted">{pct(c.share)} · <span className="text-ink">{pct(c.rejection_rate)}</span></span>
                        </div>
                        <ShareBar value={c.share} />
                      </li>
                    ))}
                  </ul>
                  <p className="mt-3 text-xs text-muted">Share of transactions · rejection rate</p>
                </Panel>
              </div>

              <MerchantForecast merchantId={m.merchant_id} />

              <div className="mb-3">
                <Segmented label="Merchant records" value={tab} onChange={(v) => set({ tab: v === "anomalies" ? undefined : v }, true)}
                  options={[{ value: "anomalies", label: "Flagged days" }, { value: "incidents", label: "Incidents" }, { value: "transactions", label: "Transactions" }]} />
              </div>
              {tab === "anomalies" && <MerchantAnomalies id={id} />}
              {tab === "incidents" && <MerchantIncidents id={id} />}
              {tab === "transactions" && <MerchantTransactions id={id} range={range} channel={only} />}
            </>
          );
        })()}
    </>
  );
}

function MerchantAnomalies({ id }: { id: string }) {
  const result = useAnomalies({ merchant_id: id, split: "all", is_anomaly: "1", sort_by: "date", order: "desc", limit: 200 });
  return (
    <Panel bodyClassName="p-0" aside="Both periods">
      {result.isLoading ? <div className="p-4"><Loading /></div>
        : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="anomaly data" /></div>
        : !result.data?.items.length ? <div className="p-4"><Empty title="The model flagged no day for this merchant" /></div>
        : (
          <ul className="divide-y divide-rule-soft">
            {result.data.items.map((a) => (
              <li key={a.date}>
                <Link to={`/anomalies/${a.merchant_id}/${a.date}`} className="grid grid-cols-[7rem_1fr_auto] items-center gap-3 px-4 py-2.5 text-[0.8125rem] hover:bg-ledger">
                  <span className="num font-medium">{day(a.date)}<span className="block text-2xs font-normal text-muted">{a.split === "test" ? "evaluation" : "history"}</span></span>
                  <span className="min-w-0"><span className="block">{typeLabel(a.anomaly_type)}</span>
                    <span className="num block truncate text-xs text-muted">{signalLabel(a.signal)} · {indicatorValue(a.indicator, a.observed_value)} vs {indicatorValue(a.indicator, a.reference_value)}</span></span>
                  <span className="flex items-center gap-2"><span className="num text-xs text-muted">{decimal(a.anomaly_score, 0)}</span><CriticalityTag value={a.criticality} /></span>
                </Link>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  );
}

function MerchantIncidents({ id }: { id: string }) {
  const result = useIncidents({ merchant_id: id, split: "all", sort_by: "start_date", order: "desc", limit: 100 });
  return (
    <Panel bodyClassName="p-0" aside="Both periods; ranks are within each period">
      {result.isLoading ? <div className="p-4"><Loading /></div>
        : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="incident data" /></div>
        : !result.data?.items.length ? <div className="p-4"><Empty title="This merchant is not part of any incident" /></div>
        : (
          <ul className="divide-y divide-rule-soft">
            {result.data.items.map((i) => (
              <li key={i.incident_id}>
                <Link to={`/incidents/${i.incident_id}`} className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5 text-[0.8125rem] hover:bg-ledger">
                  <span className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{typeLabel(i.incident_type)}</span><StatusChip status={i.status} />{i.scope === "shared" && <SharedTag />}
                    <span className="num text-xs text-muted">{i.incident_id}</span>
                  </span>
                  <span className="num text-xs text-muted"><Dates start={i.start_date} end={i.end_date} /> · rank {i.priority_rank} in {i.split === "test" ? "evaluation" : "history"}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  );
}

function MerchantTransactions({ id, range, channel }: { id: string; range: { start_date: string; end_date: string }; channel?: string }) {
  const { get, set } = useUrlState();
  const status = get("status");
  const offset = Number(get("offset", "0")) || 0;
  const result = useTransactions({ merchant_id: id, start_date: range.start_date, end_date: range.end_date, channel, status: status || undefined, limit: TX_PAGE, offset });
  return (
    <Panel bodyClassName="p-0">
      <div className="flex flex-wrap items-end justify-between gap-3 border-b border-rule-soft p-3">
        <Select label="Status" value={status} onChange={(v) => set({ status: v })}
          options={[{ value: "", label: "Any status" }, ...["Accepted", "Declined", "Cancelled", "Refunded"].map((s) => ({ value: s, label: s }))]} />
        {result.data && <Pager total={result.data.total} limit={TX_PAGE} offset={offset} onChange={(o) => set({ offset: o ? String(o) : undefined }, false)} />}
      </div>
      {result.isLoading ? <div className="p-4"><Loading /></div>
        : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="transactions" /></div>
        : !result.data?.items.length ? <div className="p-4"><Empty title="No transactions match" /></div>
        : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[620px] text-left text-[0.8125rem]">
              <thead className="border-b border-rule text-xs text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">Time</th>
                  <th scope="col" className="py-2.5 font-medium">Transaction</th>
                  <th scope="col" className="py-2.5 font-medium">Channel</th>
                  <th scope="col" className="py-2.5 font-medium">Status</th>
                  <th scope="col" className="py-2.5 pr-4 text-right font-medium">Amount</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule-soft">
                {result.data.items.map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="num px-4 py-2 text-ink-soft">{day(t.date)} {t.transaction_date.slice(11, 16)}</td>
                    <td className="num py-2 text-muted">{t.transaction_id}</td>
                    <td className="py-2">{t.payment_channel}</td>
                    <td className={`py-2 ${t.transaction_status === "Declined" ? "font-medium text-active" : ""}`}>{t.transaction_status}</td>
                    <td className="num py-2 pr-4 text-right">{t.amount === null ? "n/a" : amount(t.amount)}{t.amount_is_negative ? <span className="block text-2xs text-muted">negative in source</span> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      <div className="border-t border-rule-soft px-4 py-2.5"><Note>Individual records from the cleaned dataset. No card information is shown or available here.</Note></div>
    </Panel>
  );
}
