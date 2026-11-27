import { Link } from "react-router";
import { useAnomalies, useFilterOptions, usePeriods } from "../api/hooks";
import { DataPeriodBadge } from "../components/Shell";
import { DateField, MerchantField, Pager, ResetButton, Segmented, Select, useUrlState } from "../components/controls";
import { CriticalityTag, Empty, ErrorState, Loading, Note, PageHeader, Panel, SplitTag } from "../components/ui";
import { day, decimal, indicatorLabel, indicatorValue, signalLabel, signedPct, typeLabel } from "../lib/format";

const PAGE = 50;
// Values of outputs/anomalies.csv (docs/contracts.md §2; D-017 for the criticality bands).
const TYPES = ["INTERRUPTION", "DROP_VOLUME", "SPIKE_DECLINED", "ATYPICAL_SURGE", "SPIKE_AMOUNT", "ATYPICAL_PATTERN", "NORMAL"];
const CRITICALITY = ["critical", "high", "medium", "low", "none"];

export default function Anomalies() {
  const { get, set } = useUrlState();
  const options = useFilterOptions();
  const { train, lastDay } = usePeriods();
  const f = {
    split: get("split", "test"), is_anomaly: get("is_anomaly", "1"), signal: get("signal"), anomaly_type: get("anomaly_type"),
    criticality: get("criticality"), merchant_id: get("merchant_id"), category: get("category"),
    start_date: get("start_date"), end_date: get("end_date"), min_score: get("min_score"),
    sort_by: get("sort_by", "anomaly_score"), order: get("order", "desc"), offset: Number(get("offset", "0")) || 0,
  };
  const result = useAnomalies({ ...f, min_score: f.min_score ? Number(f.min_score) : undefined, limit: PAGE });
  const merchants = (options.data?.merchants ?? []).map((m) => m.merchant_id);
  const filtered = Boolean(f.signal || f.anomaly_type || f.criticality || f.merchant_id || f.category || f.start_date || f.end_date || f.min_score);

  return (
    <>
      <PageHeader title="Anomaly explorer"
        lead="Merchant-days scored by the detection model. Each row is one merchant on one day, with the evidence behind its score.">
        <DataPeriodBadge className="text-right" />
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Which days" value={f.is_anomaly} onChange={(v) => set({ is_anomaly: v === "1" ? undefined : v })}
          options={[{ value: "1", label: "Flagged" }, { value: "0", label: "Not flagged" }, { value: "all", label: "All scored days" }]} />
        <Segmented label="Period" value={f.split} onChange={(v) => set({ split: v === "test" ? undefined : v })}
          options={[{ value: "test", label: "Evaluation period" }, { value: "train", label: "History" }, { value: "all", label: "Both" }]} />
      </div>

      <Panel className="mb-4" bodyClassName="flex flex-wrap items-end gap-3 p-3">
        <MerchantField value={f.merchant_id} onChange={(v) => set({ merchant_id: v })} merchants={merchants} />
        <Select label="Category" value={f.category} onChange={(v) => set({ category: v })}
          options={[{ value: "", label: "All categories" }, ...(options.data?.categories ?? []).map((c) => ({ value: c, label: c }))]} />
        <Select label="Signal" value={f.signal} onChange={(v) => set({ signal: v })}
          options={[{ value: "", label: "Any signal" }, ...["S1", "S2", "S3", "S4", "S5"].map((s) => ({ value: s, label: signalLabel(s) }))]} />
        <Select label="Type" value={f.anomaly_type} onChange={(v) => set({ anomaly_type: v })}
          options={[{ value: "", label: "Any type" }, ...TYPES.map((t) => ({ value: t, label: typeLabel(t) }))]} />
        <Select label="Criticality" value={f.criticality} onChange={(v) => set({ criticality: v })}
          options={[{ value: "", label: "Any" }, ...CRITICALITY.map((c) => ({ value: c, label: c[0].toUpperCase() + c.slice(1) }))]} />
        <Select label="Minimum score" value={f.min_score} onChange={(v) => set({ min_score: v })}
          options={[{ value: "", label: "Any" }, ...[80, 95, 98, 100].map((s) => ({ value: String(s), label: `${s}+` }))]} />
        <DateField label="From" value={f.start_date} onChange={(v) => set({ start_date: v })} min={train?.start_date} max={lastDay} />
        <DateField label="Until" value={f.end_date} onChange={(v) => set({ end_date: v })} min={train?.start_date} max={lastDay} />
        <Select label="Sort by" value={`${f.sort_by}:${f.order}`}
          onChange={(v) => { const [s, o] = v.split(":"); set({ sort_by: s === "anomaly_score" ? undefined : s, order: o === "desc" ? undefined : o }); }}
          options={[{ value: "anomaly_score:desc", label: "Highest score" }, { value: "date:desc", label: "Newest first" }, { value: "date:asc", label: "Oldest first" }]} />
        {filtered && <ResetButton onClick={() => set({ signal: undefined, anomaly_type: undefined, criticality: undefined, merchant_id: undefined, category: undefined, start_date: undefined, end_date: undefined, min_score: undefined })} />}
      </Panel>

      <Panel bodyClassName="p-0">
        {result.isLoading ? <div className="p-4"><Loading rows={8} /></div>
          : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="anomaly data" /></div>
          : !result.data?.items.length ? <div className="p-4"><Empty title="No scored days match these filters">Clear a filter or widen the period.</Empty></div>
          : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-left text-[0.8125rem]">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    <th scope="col" className="px-4 py-2.5 font-medium">Date</th>
                    <th scope="col" className="py-2.5 font-medium">Merchant</th>
                    <th scope="col" className="py-2.5 font-medium">Type and signal</th>
                    <th scope="col" className="py-2.5 font-medium">Score</th>
                    <th scope="col" className="py-2.5 font-medium">Criticality</th>
                    <th scope="col" className="py-2.5 font-medium">Indicator</th>
                    <th scope="col" className="py-2.5 pr-4 text-right font-medium">Observed vs reference</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule-soft">
                  {result.data.items.map((a) => (
                    <tr key={`${a.merchant_id}-${a.date}`} className="hover:bg-ledger/60">
                      <td className="num px-4 py-2.5">
                        <Link to={`/anomalies/${a.merchant_id}/${a.date}`} className="font-medium text-ink hover:text-teal hover:underline">{day(a.date)}</Link>
                        {f.split === "all" && <span className="block text-2xs text-muted">{a.split === "test" ? "evaluation" : "history"}</span>}
                      </td>
                      <td className="num py-2.5"><Link to={`/merchants/${a.merchant_id}`} className="text-ink-soft hover:text-teal hover:underline">{a.merchant_id}</Link>
                        <span className="block text-xs text-muted">{a.merchant_category}</span></td>
                      <td className="py-2.5 text-ink-soft">{typeLabel(a.anomaly_type)}<span className="block text-xs text-muted">{a.signal ? signalLabel(a.signal) : "not flagged"}</span></td>
                      <td className="num py-2.5 font-medium">{decimal(a.anomaly_score, 1)}</td>
                      <td className="py-2.5"><CriticalityTag value={a.criticality} /></td>
                      <td className="py-2.5 text-ink-soft">{indicatorLabel(a.indicator)}</td>
                      <td className="num py-2.5 pr-4 text-right text-ink-soft">
                        {indicatorValue(a.indicator, a.observed_value)} <span className="text-muted">vs {indicatorValue(a.indicator, a.reference_value)}</span>
                        {a.deviation_pct !== null && <span className="block text-xs text-muted">{signedPct(a.deviation_pct, 0)}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        {result.data && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule-soft px-4 py-3">
            <span className="flex items-center gap-2 text-xs text-muted"><SplitTag split={f.split} /> Score 0–100; 95 or more is flagged.</span>
            <Pager total={result.data.total} limit={PAGE} offset={f.offset} onChange={(o) => set({ offset: o ? String(o) : undefined }, false)} />
          </div>
        )}
      </Panel>
      {result.data?.note && <div className="mt-4"><Note>{result.data.note}</Note></div>}
    </>
  );
}
