import { clsx } from "clsx";
import { Link } from "react-router";
import type { Incident } from "../api/types";
import { decimal, plainText, typeLabel } from "../lib/format";
import { Dates, SharedTag, StatusChip } from "./ui";

// Priority weights (provisional). Shown next to the components so the score can be read back.
export const WEIGHTS = [
  { key: "impact", label: "Impact", weight: 0.4 },
  { key: "urgency", label: "Urgency", weight: 0.25 },
  { key: "confidence", label: "Confidence", weight: 0.2 },
  { key: "actionability", label: "Actionability", weight: 0.15 },
] as const;

/** The four priority components as bars; each bar's filled part is the component's weighted contribution. */
export function PriorityBreakdown({ incident, compact = false }: { incident: Incident; compact?: boolean }) {
  return (
    <dl className={clsx("grid gap-x-4", compact ? "grid-cols-4 gap-y-1" : "gap-y-2.5")}>
      {WEIGHTS.map(({ key, label, weight }) => {
        const value = incident[key];
        return (
          <div key={key} className={compact ? "" : "grid grid-cols-[7.5rem_1fr_6.5rem] items-center gap-3"}>
            <dt className={clsx("text-muted", compact ? "text-2xs" : "text-[0.8125rem]")}>
              {label}{!compact && <span className="num text-faint"> × {weight.toFixed(2)}</span>}
            </dt>
            <dd className="h-1.5 rounded-full bg-rule-soft" aria-hidden>
              <div className="h-1.5 rounded-full bg-ink-soft" style={{ width: `${value}%` }} />
            </dd>
            {!compact && (
              <dd className="num text-right text-[0.8125rem] text-ink">
                {decimal(value, 1)} <span className="text-muted">→ {decimal(value * weight, 1)}</span>
              </dd>
            )}
            {compact && <dd className="sr-only">{label} {decimal(value, 0)}</dd>}
          </div>
        );
      })}
    </dl>
  );
}

// One neutral ramp, darkest = largest weight (validated: monotone lightness, light end 2.3:1 on white).
const SEGMENT_COLORS = ["#1c2532", "#4d5869", "#7a8596", "#a3acb9"];

/** The priority score as one bar: its length is the score, its four segments the weighted contributions. */
export function PriorityStack({ incident }: { incident: Incident }) {
  const label = WEIGHTS.map(({ key, label, weight }) => `${label} ${decimal(incident[key] * weight, 1)}`).join(", ");
  return (
    <div className="flex h-2 w-full overflow-hidden rounded-full bg-rule-soft" role="img"
      aria-label={`Priority ${decimal(incident.priority_score, 1)}: ${label}`}>
      {WEIGHTS.map(({ key, weight }, i) => (
        <div key={key} style={{ width: `${incident[key] * weight}%`, background: SEGMENT_COLORS[i] }}
          className={i < 3 ? "border-r border-white" : ""} />
      ))}
    </div>
  );
}

export function PriorityLegend() {
  return (
    <span className="inline-flex flex-wrap items-center gap-x-3 gap-y-1 text-2xs font-normal text-muted">
      {WEIGHTS.map(({ key, label, weight }, i) => (
        <span key={key} className="inline-flex items-center gap-1">
          <span aria-hidden className="inline-block size-2 rounded-[2px]" style={{ background: SEGMENT_COLORS[i] }} />
          {label} {weight.toFixed(2)}
        </span>
      ))}
    </span>
  );
}

/** One line of the triage queue (used on the overview). */
export function QueueItem({ incident }: { incident: Incident }) {
  return (
    <li>
      <Link to={`/incidents/${incident.incident_id}`}
        className="grid grid-cols-[2.25rem_1fr_auto] items-start gap-3 px-4 py-3 hover:bg-ledger focus-visible:bg-ledger">
        <span className="num pt-0.5 text-lg font-semibold leading-none text-ink">{incident.priority_rank}</span>
        <span className="min-w-0">
          <span className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-ink">{typeLabel(incident.incident_type)}</span>
            <StatusChip status={incident.status} />
            {incident.scope === "shared" && <SharedTag />}
          </span>
          <span className="num mt-0.5 block truncate text-xs text-muted">
            {incident.incident_id} · {incident.merchant_count > 1 ? `${incident.merchant_count} merchants` : incident.merchant_ids}
            {incident.channels ? ` · ${incident.channels}` : ""} · <Dates start={incident.start_date} end={incident.end_date} />
          </span>
          {incident.suggested_action && (
            <span className="mt-1 line-clamp-2 block text-[0.8125rem] text-ink-soft">{plainText(incident.suggested_action)}</span>
          )}
        </span>
        <span className="num text-right">
          <span className="block text-[0.9375rem] font-semibold text-ink">{decimal(incident.priority_score, 1)}</span>
          <span className="block text-2xs text-muted">priority</span>
        </span>
      </Link>
    </li>
  );
}
