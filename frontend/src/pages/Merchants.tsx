import { ArrowDown, ArrowUp, Search } from "lucide-react";
import { Link } from "react-router";
import { useMerchants, usePeriods } from "../api/hooks";
import { DataPeriodBadge } from "../components/Shell";
import { ChannelField, Segmented, useChannelFilter, useUrlState } from "../components/controls";
import { Empty, ErrorState, Loading, PageHeader, Panel } from "../components/ui";
import { amount, count, day, dayRange, decimal, pct } from "../lib/format";

const COLUMNS = [
  { key: "merchant_id", label: "Merchant", numeric: false },
  { key: "transaction_count", label: "Transactions", numeric: true },
  { key: "avg_daily_transactions", label: "Per day", numeric: true },
  { key: "rejection_rate", label: "Rejection rate", numeric: true },
  { key: "total_amount", label: "Total amount", numeric: true },
  { key: "zero_activity_days", label: "Days without activity", numeric: true },
] as const;

export function usePeriodRange(period: string) {
  const { test, train, options } = usePeriods();
  if (period === "train") return train;
  if (period === "all") return options?.date_range;
  return test;
}

export default function Merchants() {
  const { get, set } = useUrlState();
  const period = get("period", "test");
  const search = get("q");
  const sortBy = get("sort_by", "merchant_id");
  const order = (get("order", sortBy === "merchant_id" ? "asc" : "desc")) as "asc" | "desc";
  const range = usePeriodRange(period);
  const periods = usePeriods();
  const { channel, channels, setChannel } = useChannelFilter();
  const result = useMerchants({ start_date: range?.start_date, end_date: range?.end_date, channel: channel || undefined, sort_by: sortBy, order }, Boolean(range));

  const needle = search.trim().toLowerCase();
  const rows = (result.data?.items ?? []).filter((m) => !needle || m.merchant_id.toLowerCase().includes(needle) || m.merchant_category.toLowerCase().includes(needle));

  const sort = (key: string) => {
    if (key === sortBy) set({ order: order === "asc" ? "desc" : "asc" });
    else set({ sort_by: key === "merchant_id" ? undefined : key, order: undefined });
  };

  return (
    <>
      <PageHeader title="Merchants" lead={range ? `Activity per merchant, ${dayRange(range.start_date, range.end_date)}${channel ? `, ${channel} payments only` : ""}.` : undefined}>
        <DataPeriodBadge className="text-right" />
      </PageHeader>
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <label className="relative block w-full max-w-xs">
          <span className="sr-only">Search merchants</span>
          <Search aria-hidden className="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-faint" />
          <input type="search" value={search} onChange={(e) => set({ q: e.target.value })} placeholder="Search by merchant or category"
            className="h-9 w-full rounded-sm border border-rule bg-white pl-8 pr-2 text-[0.8125rem] placeholder:text-faint" />
        </label>
        <div className="flex flex-wrap items-end gap-3">
          <ChannelField value={channel} onChange={setChannel} channels={channels} />
          <Segmented label="Period" value={period} onChange={(v) => set({ period: v === "test" ? undefined : v })}
            options={[{ value: "test", label: "Evaluation period" }, { value: "train", label: "History" }, { value: "all", label: "Both" }]} />
        </div>
      </div>
      <Panel bodyClassName="p-0">
        {periods.error ? <div className="p-4"><ErrorState error={periods.error} onRetry={periods.refetch} what="dataset information" /></div>
          : result.isLoading || !range ? <div className="p-4"><Loading rows={8} /></div>
          : result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="merchant data" /></div>
          : rows.length === 0 ? <div className="p-4"><Empty title="No merchant matches this search" /></div>
          : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[760px] text-left text-[0.8125rem]">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    {COLUMNS.map((c) => (
                      <th key={c.key} scope="col" aria-sort={sortBy === c.key ? (order === "asc" ? "ascending" : "descending") : "none"}
                        className={c.numeric ? "py-2.5 pr-4 text-right font-medium" : "px-4 py-2.5 font-medium"}>
                        <button type="button" onClick={() => sort(c.key)} className="inline-flex items-center gap-1 hover:text-ink">
                          {c.label}
                          {sortBy === c.key && (order === "asc" ? <ArrowUp aria-hidden className="size-3" /> : <ArrowDown aria-hidden className="size-3" />)}
                        </button>
                      </th>
                    ))}
                    <th scope="col" className="py-2.5 pr-4 font-medium">Last activity</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule-soft">
                  {rows.map((m) => (
                    <tr key={m.merchant_id} className="hover:bg-ledger/60">
                      <td className="px-4 py-2.5">
                        <Link to={`/merchants/${m.merchant_id}`} className="num font-medium text-ink hover:text-brand-ink hover:underline">{m.merchant_id}</Link>
                        <span className="block text-xs text-muted">{m.merchant_category}{m.has_training_history ? "" : " · new merchant"}</span>
                      </td>
                      <td className="num py-2.5 pr-4 text-right">{count(m.transaction_count)}</td>
                      <td className="num py-2.5 pr-4 text-right">{decimal(m.avg_daily_transactions, 1)}</td>
                      <td className="num py-2.5 pr-4 text-right">{pct(m.rejection_rate)}</td>
                      <td className="num py-2.5 pr-4 text-right">{amount(m.total_amount)}</td>
                      <td className="num py-2.5 pr-4 text-right">{count(m.zero_activity_days)}</td>
                      <td className="num py-2.5 pr-4 text-ink-soft">{day(m.last_activity_date)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        {result.data && <p className="num border-t border-rule-soft px-4 py-3 text-xs text-muted">{rows.length} of {result.data.total} merchants</p>}
      </Panel>
    </>
  );
}
