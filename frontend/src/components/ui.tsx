// Small, shared building blocks. One border weight, one radius, status colours only for status.
import { useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { AlertTriangle, Info, RotateCw } from "lucide-react";
import type { ReactNode } from "react";
import { ApiError, isConnectionError } from "../api/client";
import { refetchFailed } from "./ApiStatus";
import type { Incident } from "../api/types";
import { day, NA } from "../lib/format";

export function Panel({ title, aside, children, className, bodyClassName, id }: {
  title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; bodyClassName?: string; id?: string;
}) {
  return (
    <section id={id} className={clsx("rounded-md border border-rule bg-panel", className)} aria-labelledby={id ? `${id}-title` : undefined}>
      {title !== undefined && (
        <header className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-rule-soft px-4 py-3">
          <h2 id={id ? `${id}-title` : undefined} className="text-[0.9375rem] font-semibold text-ink">{title}</h2>
          {aside && <div className="text-xs text-muted">{aside}</div>}
        </header>
      )}
      <div className={clsx("p-4", bodyClassName)}>{children}</div>
    </section>
  );
}

export function PageHeader({ title, lead, children }: { title: ReactNode; lead?: ReactNode; children?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        <h1 className="text-[1.625rem] font-semibold leading-tight tracking-[-0.01em] text-ink">{title}</h1>
        {lead && <p className="mt-1.5 text-[0.9375rem] text-muted">{lead}</p>}
      </div>
      {children}
    </div>
  );
}

// --- status and tags --------------------------------------------------------------------

const STATUS_STYLE: Record<Incident["status"], { label: string; className: string }> = {
  detected: { label: "Detected", className: "bg-active-soft text-active border-active/30" },
  active: { label: "Active", className: "bg-active-soft text-active border-active/30" },
  recovering: { label: "Recovering", className: "bg-recovering-soft text-recovering border-recovering/30" },
  resolved: { label: "Resolved", className: "bg-resolved-soft text-resolved border-resolved/30" },
};

export function StatusChip({ status }: { status: Incident["status"] }) {
  const s = STATUS_STYLE[status];
  return (
    <span className={clsx("inline-flex items-center gap-1.5 rounded-sm border px-1.5 py-0.5 text-xs font-medium", s.className)}>
      <span aria-hidden className="size-1.5 rounded-full bg-current" />
      {s.label}
    </span>
  );
}

export const isOpen = (status: Incident["status"]) => status !== "resolved";

export function SharedTag({ long = false }: { long?: boolean }) {
  return (
    <span className="inline-flex items-center rounded-sm border border-shared/30 bg-shared-soft px-1.5 py-0.5 text-xs font-medium text-shared">
      {long ? "Possible shared incident" : "Shared"}
    </span>
  );
}

/** The model's severity band for one merchant-day. Deliberately neutral: it is not an E3 status. */
export function CriticalityTag({ value }: { value: string | null }) {
  if (!value) return <span className="text-muted">{NA}</span>;
  const strong = value === "critical" || value === "high";
  return (
    <span className={clsx("inline-flex rounded-sm px-1.5 py-0.5 text-xs font-medium capitalize",
      strong ? "bg-ink text-white" : "border border-rule text-ink-soft")}>
      {value}
    </span>
  );
}

export function SplitTag({ split }: { split: string }) {
  return (
    <span className="inline-flex rounded-sm border border-rule px-1.5 py-0.5 text-xs text-muted">
      {split === "test" ? "Evaluation period" : split === "train" ? "History (training)" : "Both periods"}
    </span>
  );
}

// --- notes ------------------------------------------------------------------------------

export function Note({ children, tone = "info" }: { children: ReactNode; tone?: "info" | "shared" | "caution" }) {
  const styles = {
    info: "border-rule bg-ledger text-ink-soft",
    shared: "border-shared/30 bg-shared-soft text-shared",
    caution: "border-recovering/30 bg-recovering-soft text-[#7a4108]",
  }[tone];
  return (
    <div className={clsx("flex gap-2 rounded-md border px-3 py-2 text-[0.8125rem] leading-snug", styles)}>
      <Info aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div>{children}</div>
    </div>
  );
}

export const Provisional = () => (
  <span className="rounded-sm border border-dashed border-faint px-1 text-2xs font-medium text-muted">provisional</span>
);

// --- states -------------------------------------------------------------------------------

export function Loading({ rows = 4, label = "Loading" }: { rows?: number; label?: string }) {
  return (
    <div role="status" aria-live="polite" className="space-y-2.5">
      <span className="sr-only">{label}…</span>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-3.5 animate-pulse rounded-sm bg-rule-soft" style={{ width: `${92 - i * 11}%` }} />
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-rule px-4 py-8 text-center">
      <p className="font-medium text-ink">{title}</p>
      {children && <div className="mt-1 text-[0.8125rem] text-muted">{children}</div>}
    </div>
  );
}

export function ErrorState({ error, onRetry, what = "data" }: { error: unknown; onRetry?: () => void; what?: string }) {
  const client = useQueryClient();
  const status = error instanceof ApiError ? error.status : undefined;
  const message = error instanceof Error ? error.message : String(error);
  const title = status === 500 ? `The ${what} is unavailable` : status === 404 ? "Not found" : `The ${what} could not be loaded`;
  // After a connection failure every pending query failed too, so "Try again" re-runs all of them.
  const retry = onRetry && (() => { onRetry(); if (isConnectionError(error)) void refetchFailed(client); });
  return (
    <div role="alert" className="rounded-md border border-active/30 bg-active-soft px-4 py-3 text-[0.8125rem] text-active">
      <div className="flex items-start gap-2">
        <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0" />
        <div className="min-w-0">
          <p className="font-semibold">{title}</p>
          <p className="mt-0.5 break-words text-[#7d1d14]">{message}</p>
          {retry && (
            <button type="button" onClick={retry}
              className="mt-2 inline-flex items-center gap-1.5 rounded-sm border border-active/40 bg-white px-2 py-1 text-xs font-medium text-active hover:bg-active-soft">
              <RotateCw aria-hidden className="size-3.5" /> Try again
            </button>
          )}
        </div>
      </div>
    </div>
  );
}

// --- figures ------------------------------------------------------------------------------

export function Stat({ label, value, sub, className }: { label: ReactNode; value: ReactNode; sub?: ReactNode; className?: string }) {
  return (
    <div className={className}>
      <dt className="text-[0.8125rem] text-muted">{label}</dt>
      <dd className="num mt-0.5 text-[1.375rem] font-semibold leading-tight text-ink">{value}</dd>
      {sub && <dd className="num mt-0.5 text-xs text-muted">{sub}</dd>}
    </div>
  );
}

/** A horizontal share bar (breakdowns). */
export function ShareBar({ value, tone = "ink" }: { value: number | null; tone?: "ink" | "teal" }) {
  const w = value === null ? 0 : Math.max(0, Math.min(1, value)) * 100;
  return (
    <div className="h-1.5 w-full rounded-full bg-rule-soft" aria-hidden>
      <div className={clsx("h-1.5 rounded-full", tone === "teal" ? "bg-teal" : "bg-ink-soft")} style={{ width: `${w}%` }} />
    </div>
  );
}

export const Dates = ({ start, end }: { start: string; end: string }) => (
  <span className="num whitespace-nowrap">{start === end ? day(start) : `${day(start, false)} – ${day(end)}`}</span>
);
