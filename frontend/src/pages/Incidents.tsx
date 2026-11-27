import { ChevronDown, ChevronRight } from "lucide-react";
import { Fragment, useState } from "react";
import { Link } from "react-router";
import { useFilterOptions, useIncidents, usePeriods } from "../api/hooks";
import { DataPeriodBadge } from "../components/Shell";
import { DateField, MerchantField, Pager, ResetButton, Segmented, Select, useUrlState } from "../components/controls";
import { PriorityBreakdown, PriorityLegend, PriorityStack } from "../components/incident";
import { Dates, Empty, ErrorState, Loading, Note, PageHeader, Panel, Provisional, SharedTag, SplitTag, StatusChip } from "../components/ui";
import { decimal, plainText, typeLabel } from "../lib/format";

const PAGE = 25;
// incident_type values documented in docs/contracts.md §4.1.
const TYPES = ["CHANNEL_REJECTION", "CATEGORY_ACTIVITY_LOSS", "MERCHANT_INTERRUPTION", "MERCHANT_ACTIVITY_DROP",
  "MERCHANT_REJECTION", "MERCHANT_SURGE", "MERCHANT_ATYPICAL"];

export default function Incidents() {
  const { get, set } = useUrlState();
  const { lastDay, train } = usePeriods();
  const options = useFilterOptions();
  const [expanded, setExpanded] = useState<string | null>(null);

  const f = {
    split: get("split", "test"), scope: get("scope"), status: get("status"), incident_type: get("incident_type"),
    merchant_id: get("merchant_id"), start_date: get("start_date"), end_date: get("end_date"),
    min_priority: get("min_priority"), sort_by: get("sort_by", "priority_rank"), order: get("order", "asc"),
    offset: Number(get("offset", "0")) || 0,
  };
  const query = { ...f, min_priority: f.min_priority ? Number(f.min_priority) : undefined, limit: PAGE };
  const result = useIncidents(query);
  // Counts for the tabs, under the same filters except scope.
  const allScopes = useIncidents({ ...query, scope: undefined, limit: 1000, offset: 0 });
  const counts = { all: allScopes.data?.total, shared: allScopes.data?.items.filter((i) => i.scope === "shared").length };

  const merchants = (options.data?.merchants ?? []).map((m) => m.merchant_id);
  const filtered = Boolean(f.status || f.incident_type || f.merchant_id || f.start_date || f.end_date || f.min_priority);

  return (
    <>
      <PageHeader title="Incident queue"
        lead="Every incident, most important first. Each period is ranked on its own. Open a row to see why it is ranked there.">
        <DataPeriodBadge className="text-right" />
      </PageHeader>

      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Incident scope" value={f.scope || "all"} onChange={(v) => set({ scope: v === "all" ? undefined : v })}
          options={[
            { value: "all", label: "All", count: counts.all },
            { value: "shared", label: "Possible shared", count: counts.shared },
            { value: "merchant", label: "Single-merchant", count: counts.all !== undefined && counts.shared !== undefined ? counts.all - counts.shared : undefined },
          ]} />
        <Segmented label="Period" value={f.split} onChange={(v) => set({ split: v === "test" ? undefined : v })}
          options={[{ value: "test", label: "Evaluation period" }, { value: "train", label: "History" }, { value: "all", label: "Both" }]} />
      </div>

      <Panel className="mb-4" bodyClassName="flex flex-wrap items-end gap-3 p-3">
        <Select label="Status" value={f.status} onChange={(v) => set({ status: v })}
          options={[{ value: "", label: "Any status" }, { value: "detected", label: "Detected" }, { value: "active", label: "Active" },
            { value: "recovering", label: "Recovering" }, { value: "resolved", label: "Resolved" }]} />
        <Select label="Incident type" value={f.incident_type} onChange={(v) => set({ incident_type: v })}
          options={[{ value: "", label: "Any type" }, ...TYPES.map((t) => ({ value: t, label: typeLabel(t) }))]} />
        <MerchantField value={f.merchant_id} onChange={(v) => set({ merchant_id: v })} merchants={merchants} />
        <DateField label="Active from" value={f.start_date} onChange={(v) => set({ start_date: v })} min={train?.start_date} max={lastDay} />
        <DateField label="Active until" value={f.end_date} onChange={(v) => set({ end_date: v })} min={train?.start_date} max={lastDay} />
        <Select label="Minimum priority" value={f.min_priority} onChange={(v) => set({ min_priority: v })}
          options={[{ value: "", label: "Any" }, ...[40, 50, 60, 70].map((p) => ({ value: String(p), label: `${p}+` }))]} />
        <Select label="Sort by" value={`${f.sort_by}:${f.order}`}
          onChange={(v) => { const [s, o] = v.split(":"); set({ sort_by: s === "priority_rank" ? undefined : s, order: o === "asc" && s === "priority_rank" ? undefined : o }); }}
          options={[{ value: "priority_rank:asc", label: "Priority rank" }, { value: "priority_score:desc", label: "Priority score" },
            { value: "start_date:desc", label: "Newest first" }, { value: "start_date:asc", label: "Oldest first" }]} />
        {filtered && <ResetButton onClick={() => set({ status: undefined, incident_type: undefined, merchant_id: undefined, start_date: undefined, end_date: undefined, min_priority: undefined })} />}
      </Panel>

      {f.scope === "shared" && (
        <div className="mb-4">
          <Note tone="shared">
            A possible shared incident groups merchants flagged on the same day with shared evidence (one channel or one
            category behaving unusually across the network). Daily data cannot show that they share a cause.
          </Note>
        </div>
      )}

      <Panel bodyClassName="p-0">
        {result.isLoading ? <div className="p-4"><Loading rows={6} /></div>
          : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="incident queue" /></div>
          : !result.data?.items.length ? (
            <div className="p-4"><Empty title="No incidents match these filters">Clear a filter or switch the period to see more.</Empty></div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[860px] text-left text-[0.8125rem]">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    <th scope="col" className="w-8 px-2 py-2.5"><span className="sr-only">Expand</span></th>
                    <th scope="col" className="w-14 py-2.5 font-medium">Rank</th>
                    <th scope="col" className="w-44 py-2.5 pr-4 font-medium">Priority</th>
                    <th scope="col" className="py-2.5 font-medium">Incident</th>
                    <th scope="col" className="py-2.5 font-medium">Merchants</th>
                    <th scope="col" className="py-2.5 font-medium">Dates</th>
                    <th scope="col" className="py-2.5 pr-4 font-medium">Suggested owner <Provisional /></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule-soft">
                  {result.data.items.map((i) => {
                    const isExpanded = expanded === i.incident_id;
                    return (
                      <Fragment key={i.incident_id}>
                        <tr className="align-top hover:bg-ledger/60">
                          <td className="px-2 py-3">
                            <button type="button" onClick={() => setExpanded(isExpanded ? null : i.incident_id)}
                              aria-expanded={isExpanded} aria-controls={`why-${i.incident_id}`}
                              className="rounded-sm p-0.5 text-muted hover:bg-rule-soft hover:text-ink">
                              {isExpanded ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />}
                              <span className="sr-only">{isExpanded ? "Hide" : "Show"} why {i.incident_id} is ranked here</span>
                            </button>
                          </td>
                          <td className="num py-3 text-[1.0625rem] font-semibold text-ink">
                            {i.priority_rank}{f.split === "all" && <span className="block text-2xs font-normal text-muted">{i.split}</span>}
                          </td>
                          <td className="py-3 pr-4">
                            <span className="num font-semibold text-ink">{decimal(i.priority_score, 1)}</span>
                            <div className="mt-1.5"><PriorityStack incident={i} /></div>
                          </td>
                          <td className="py-3 pr-4">
                            <Link to={`/incidents/${i.incident_id}`} className="font-medium text-ink hover:text-brand-ink hover:underline">
                              {typeLabel(i.incident_type)}
                            </Link>
                            <div className="mt-1 flex flex-wrap items-center gap-1.5">
                              <StatusChip status={i.status} />
                              {i.scope === "shared" && <SharedTag />}
                              <span className="num text-xs text-muted">{i.incident_id}</span>
                            </div>
                          </td>
                          <td className="num py-3 pr-4 text-ink-soft">
                            {i.merchant_count > 1 ? <>{i.merchant_count} merchants<span className="block text-xs text-muted">{i.channels}</span></> : i.merchant_ids}
                          </td>
                          <td className="py-3 pr-4 text-ink-soft"><Dates start={i.start_date} end={i.end_date} /></td>
                          <td className="py-3 pr-4 text-ink-soft">{i.suggested_owner ?? "n/a"}</td>
                        </tr>
                        {isExpanded && (
                          <tr id={`why-${i.incident_id}`} className="bg-ledger/70">
                            <td />
                            <td colSpan={6} className="py-3 pr-4">
                              <div className="grid gap-4 md:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
                                <div>
                                  <h3 className="mb-2 text-xs font-medium text-muted">Priority components (weighted)</h3>
                                  <PriorityBreakdown incident={i} />
                                </div>
                                <div className="space-y-2 text-[0.8125rem] leading-relaxed text-ink-soft">
                                  <p><span className="font-medium text-ink">Status: </span>{plainText(i.status_reason)}</p>
                                  <p><span className="font-medium text-ink">First action: </span>{plainText(i.suggested_action)}</p>
                                  <Link to={`/incidents/${i.incident_id}`} className="inline-block font-medium text-brand-ink hover:underline">
                                    Open {i.incident_id}
                                  </Link>
                                </div>
                              </div>
                            </td>
                          </tr>
                        )}
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        {result.data && (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-rule-soft px-4 py-3">
            <span className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <SplitTag split={f.split} /> Priority bar: <PriorityLegend />. Ranks restart in each period; weights and roles are provisional.
            </span>
            <Pager total={result.data.total} limit={PAGE} offset={f.offset} onChange={(o) => set({ offset: o ? String(o) : undefined }, false)} />
          </div>
        )}
      </Panel>
    </>
  );
}
