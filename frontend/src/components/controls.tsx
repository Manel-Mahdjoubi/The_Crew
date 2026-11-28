// Filter controls whose state lives in the URL, so every filtered view can be shared.
import { clsx } from "clsx";
import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import { useSearchParams } from "react-router";
import { useFilterOptions } from "../api/hooks";

export function useUrlState() {
  const [params, setParams] = useSearchParams();
  const get = (key: string, fallback = "") => params.get(key) ?? fallback;
  const set = (changes: Record<string, string | undefined>, resetPage = true) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === undefined || v === "") next.delete(k); else next.set(k, v);
    }
    if (resetPage && !("offset" in changes)) next.delete("offset");
    setParams(next, { replace: true });
  };
  return { get, set, params };
}

const fieldClass = "h-8 rounded-sm border border-rule bg-white px-2 text-[0.8125rem] text-ink hover:border-faint";

export function Field({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <label className={clsx("flex flex-col gap-1", className)}>
      <span className="text-xs text-muted">{label}</span>
      {children}
    </label>
  );
}

export function Select({ label, value, onChange, options, className }: {
  label: string; value: string; onChange: (v: string) => void;
  options: { value: string; label: string }[]; className?: string;
}) {
  return (
    <Field label={label} className={className}>
      <select className={fieldClass} value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
      </select>
    </Field>
  );
}

export function DateField({ label, value, onChange, min, max }: {
  label: string; value: string; onChange: (v: string) => void; min?: string; max?: string;
}) {
  return (
    <Field label={label}>
      <input type="date" className={clsx(fieldClass, "num")} value={value} min={min} max={max}
        onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

export function MerchantField({ value, onChange, merchants, label = "Merchant" }: {
  value: string; onChange: (v: string) => void; merchants: string[]; label?: string;
}) {
  return (
    <Field label={label}>
      <select className={clsx(fieldClass, "num")} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">All merchants</option>
        {merchants.map((m) => <option key={m} value={m}>{m}</option>)}
      </select>
    </Field>
  );
}

/**
 * The payment-channel filter (specification §2.1), kept in the URL as ?channel=.
 * Only channels listed by /api/filters are used; any other value is ignored, never sent to the API.
 */
export function useChannelFilter() {
  const { get, set } = useUrlState();
  const { data } = useFilterOptions();
  const channels = data?.channels ?? [];
  const requested = get("channel");
  const channel = channels.includes(requested) ? requested : "";
  return { channel, channels, setChannel: (v: string) => set({ channel: v || undefined }) };
}

export function ChannelField({ value, onChange, channels }: {
  value: string; onChange: (v: string) => void; channels: string[];
}) {
  return (
    <Select label="Payment channel" value={value} onChange={onChange}
      options={[{ value: "", label: "All channels" },
        ...channels.map((c) => ({ value: c, label: c === "Unknown" ? "Unknown (missing in the data)" : c }))]} />
  );
}

/** Tabs for mutually exclusive views (rendered as a radio-like group). */
export function Segmented({ value, onChange, options, label }: {
  value: string; onChange: (v: string) => void; options: { value: string; label: string; count?: number }[]; label: string;
}) {
  return (
    <div role="tablist" aria-label={label} className="inline-flex rounded-sm border border-rule bg-white p-0.5">
      {options.map((o) => (
        <button key={o.value} type="button" role="tab" aria-selected={value === o.value} onClick={() => onChange(o.value)}
          className={clsx("rounded-[3px] px-3 py-1.5 text-[0.8125rem] transition-colors",
            value === o.value ? "bg-ink font-medium text-white" : "text-ink-soft hover:bg-ledger")}>
          {o.label}{o.count !== undefined && <span className="num ml-1.5 opacity-70">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Pager({ total, limit, offset, onChange }: {
  total: number; limit: number; offset: number; onChange: (offset: number) => void;
}) {
  if (total <= limit) return <p className="num text-xs text-muted">{total} {total === 1 ? "row" : "rows"}</p>;
  const from = offset + 1, to = Math.min(offset + limit, total);
  return (
    <div className="flex items-center gap-2 text-xs text-muted">
      <span className="num">{from}–{to} of {total}</span>
      <button type="button" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - limit))}
        className="rounded-sm border border-rule p-1 enabled:hover:bg-ledger disabled:opacity-40">
        <ChevronLeft aria-hidden className="size-4" /><span className="sr-only">Previous page</span>
      </button>
      <button type="button" disabled={to >= total} onClick={() => onChange(offset + limit)}
        className="rounded-sm border border-rule p-1 enabled:hover:bg-ledger disabled:opacity-40">
        <ChevronRight aria-hidden className="size-4" /><span className="sr-only">Next page</span>
      </button>
    </div>
  );
}

export function ResetButton({ onClick }: { onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} className="h-8 self-end rounded-sm px-2 text-[0.8125rem] text-brand-ink hover:underline">
      Clear filters
    </button>
  );
}
