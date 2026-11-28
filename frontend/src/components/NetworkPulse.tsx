// The Network Pulse: every day of the dataset, the network's daily transactions (or its rejection rate)
// against the normal level of the previous 28 days, the incidents laid on their dates, public holidays,
// and the boundary between history and the evaluation period.
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router";
import type { DailyPoint, Holiday, Incident, Period } from "../api/types";
import { count, day, pct, signedPct, signedPoints, typeLabel } from "../lib/format";

export type PulseMeasure = "transactions" | "rejection";

const STATUS_COLOR: Record<Incident["status"], string> = {
  detected: "var(--color-active)", active: "var(--color-active)",
  recovering: "var(--color-recovering)", resolved: "var(--color-resolved)",
};
const REFERENCE_DAYS = 28;
const MIN_REFERENCE_DAYS = 7;

/** Mean of the previous 28 days' network transactions (the day itself excluded). Null with < 7 past days. */
export function trailingReference(values: number[]): (number | null)[] {
  return values.map((_, i) => {
    const past = values.slice(Math.max(0, i - REFERENCE_DAYS), i);
    return past.length >= MIN_REFERENCE_DAYS ? past.reduce((a, b) => a + b, 0) / past.length : null;
  });
}

/**
 * Rejection rate of the previous 28 days taken together: their declined payments ÷ all their payments
 * (the day itself excluded), so busy days weigh more than quiet ones. Null with < 7 past days or no payments.
 */
export function trailingRate(declined: number[], totals: number[]): (number | null)[] {
  return totals.map((_, i) => {
    const from = Math.max(0, i - REFERENCE_DAYS);
    if (i - from < MIN_REFERENCE_DAYS) return null;
    const sum = (xs: number[]) => xs.slice(from, i).reduce((a, b) => a + b, 0);
    const total = sum(totals);
    return total > 0 ? sum(declined) / total : null;
  });
}

function useWidth<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(el);
    setWidth(Math.floor(el.getBoundingClientRect().width));
    return () => observer.disconnect();
  }, []);
  return [ref, width] as const;
}

/** Greedy lane packing: an incident goes into the first row whose last incident ended before it starts. */
function packRows(incidents: Incident[], index: Map<string, number>) {
  const rows: { end: number; items: Incident[] }[] = [];
  for (const inc of [...incidents].sort((a, b) => a.start_date.localeCompare(b.start_date) || a.incident_id.localeCompare(b.incident_id))) {
    const start = index.get(inc.start_date) ?? 0;
    const end = index.get(inc.end_date) ?? start;
    const row = rows.find((r) => r.end < start - 0);
    if (row) { row.items.push(inc); row.end = end; } else rows.push({ end, items: [inc] });
  }
  return rows.map((r) => r.items);
}

/** A small diamond: the public-holiday marker, in the chart and in its legend. */
const diamond = (cx: number, top: number) => `M${cx.toFixed(1)},${top} l4,4 l-4,4 l-4,-4 z`;

export function NetworkPulse({ daily, incidents, test, measure = "transactions", holidays = [], channel }: {
  daily: DailyPoint[]; incidents: Incident[]; test: Period; measure?: PulseMeasure; holidays?: Holiday[];
  /** Set when the series covers one payment channel only. */
  channel?: string;
}) {
  const [wrapRef, width] = useWidth<HTMLDivElement>();
  const navigate = useNavigate();
  const [hover, setHover] = useState<number | null>(null);
  const [hoverIncident, setHoverIncident] = useState<Incident | null>(null);
  const rate = measure === "rejection";

  const dates = daily.map((d) => d.date);
  const values = useMemo(() => daily.map((d) => (rate ? d.rejection_rate : d.transaction_count)), [daily, rate]);
  const reference = useMemo(() => (rate
    ? trailingRate(daily.map((d) => d.declined_count), daily.map((d) => d.transaction_count))
    : trailingReference(daily.map((d) => d.transaction_count))), [daily, rate]);
  const index = useMemo(() => new Map(dates.map((d, i) => [d, i])), [daily]);
  const holidayAt = useMemo(() => new Map(holidays.filter((h) => index.has(h.date)).map((h) => [h.date, h.name])), [holidays, index]);
  const shared = incidents.filter((i) => i.scope === "shared");
  const rows = useMemo(() => packRows(incidents.filter((i) => i.scope === "merchant"), index), [incidents, index]);

  const compact = width < 640;
  const left = compact ? 34 : 46, right = 10, top = 26;
  const plotH = compact ? 120 : 160;
  const laneGap = 40, laneH = 9, lanePad = 4;
  const sharedRows = shared.length ? 1 : 0;
  const laneTop = top + plotH + laneGap;
  const height = laneTop + (sharedRows + rows.length) * (laneH + lanePad) + 22;
  const innerW = Math.max(0, width - left - right);
  const n = dates.length;
  const band = n ? innerW / n : 0;
  const x = (i: number) => left + i * band;
  const maxV = Math.max(rate ? 0.01 : 1, ...values.map((v) => v ?? 0), ...reference.map((r) => r ?? 0)) * 1.08;
  const y = (v: number) => top + plotH - (v / maxV) * plotH;
  const boundary = index.get(test.start_date);

  const refPath = reference.reduce<string[]>((parts, r, i) => {
    if (r === null) return parts;
    const cmd = parts.length && reference[i - 1] !== null ? "L" : "M";
    parts.push(`${cmd}${(x(i) + band / 2).toFixed(1)},${y(r).toFixed(1)}`);
    return parts;
  }, []).join(" ");
  const pathLength = Math.ceil(innerW * 1.6);

  const yTicks = niceTicks(maxV);
  const unit = yTicks.length > 1 ? yTicks[1] - yTicks[0] : 1;
  const tickLabel = (t: number) => (rate ? `${(t * 100).toFixed(unit < 0.01 ? 1 : 0)}%` : t.toLocaleString("en-GB"));
  const show = (v: number | null) => (v === null ? "n/a" : rate ? pct(v, 1) : count(v));
  const monthTicks = dates.map((d, i) => ({ d, i })).filter(({ d }) => d.endsWith("-01"));

  const segment = (inc: Incident, row: number, color: string) => {
    const s = index.get(inc.start_date), e = index.get(inc.end_date);
    if (s === undefined || e === undefined) return null;
    const yRow = laneTop + row * (laneH + lanePad);
    const label = `${inc.incident_id}, ${typeLabel(inc.incident_type)}, ${inc.status}, ${day(inc.start_date)} to ${day(inc.end_date)}`;
    const go = () => navigate(`/incidents/${inc.incident_id}`);
    return (
      <g key={inc.incident_id} role="link" tabIndex={0} aria-label={label} className="cursor-pointer outline-none [&:focus-visible>rect]:stroke-ink"
        onClick={go} onKeyDown={(ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); go(); } }}
        onMouseEnter={() => setHoverIncident(inc)} onMouseLeave={() => setHoverIncident(null)}
        onFocus={() => setHoverIncident(inc)} onBlur={() => setHoverIncident(null)}>
        <rect x={x(s) + 1} y={yRow} width={Math.max(band * (e - s + 1) - 2, 4)} height={laneH} rx={2}
          fill={color} strokeWidth={2} opacity={inc.split === "train" ? 0.55 : 1} />
      </g>
    );
  };

  const hovered = hover !== null ? daily[hover] : null;
  const hoveredValue = hover !== null ? values[hover] : null;
  const hoveredRef = hover !== null ? reference[hover] : null;
  const what = (rate ? "Daily network rejection rate" : "Daily network transactions") + (channel ? ` on ${channel}` : "");
  const holidayText = holidayAt.size
    ? `, and ${holidayAt.size} public ${holidayAt.size === 1 ? "holiday" : "holidays"} (${[...holidayAt.keys()].map((d) => day(d)).join(", ")})`
    : "";

  return (
    <figure className="m-0">
      <div ref={wrapRef} className="relative w-full" onMouseLeave={() => setHover(null)}>
        {width > 0 && n > 0 && (
          <svg width={width} height={height} role="img"
            aria-label={`${what} from ${day(dates[0])} to ${day(dates[n - 1])}, with ${rate ? "its" : "their"} 28-day reference and ${incidents.length} incidents${holidayText}.`}>
            {/* history vs evaluation */}
            {boundary !== undefined && (
              <>
                <rect x={left} y={top - 6} width={x(boundary) - left} height={plotH + 6} fill="var(--color-ledger)" />
                <line x1={x(boundary)} x2={x(boundary)} y1={top - 16} y2={laneTop - 8} stroke="var(--color-ink)" strokeWidth={1} />
                <text x={x(boundary) - 6} y={top - 10} textAnchor="end" className="fill-muted text-[11px]">{compact ? "History" : "History (training)"}</text>
                <text x={x(boundary) + 6} y={top - 10} className="fill-ink text-[11px] font-medium">{compact ? "Evaluation" : "Evaluation period"}</text>
              </>
            )}
            {/* y grid */}
            {yTicks.map((t) => (
              <g key={t}>
                <line x1={left} x2={width - right} y1={y(t)} y2={y(t)} stroke="var(--color-rule-soft)" />
                <text x={left - 6} y={y(t) + 3.5} textAnchor="end" className="num fill-muted text-[10px]">{tickLabel(t)}</text>
              </g>
            ))}
            {/* daily value */}
            <g className="pulse-bars">
              {values.map((v, i) => v === null ? null : (
                <rect key={dates[i]} x={x(i) + band * 0.16} y={y(v)} width={Math.max(band * 0.68, 1)} height={top + plotH - y(v)}
                  fill={i === hover ? "var(--color-ink)" : "var(--color-ink-soft)"}
                  opacity={i === hover ? 0.85 : boundary !== undefined && i < boundary ? 0.28 : 0.42} />
              ))}
            </g>
            {/* 28-day reference */}
            <path d={refPath} fill="none" stroke="var(--color-reference)" strokeWidth={2} strokeLinejoin="round"
              className="pulse-reference" style={{ ["--path-length" as string]: pathLength }} />
            {/* public holidays: a marker above the day, named when there is room */}
            {[...holidayAt].map(([date]) => {
              const cx = x(index.get(date)!) + band / 2;
              const roomRight = width - right - cx > 96;
              return (
                <g key={date} aria-hidden data-testid="holiday-marker">
                  <path d={diamond(cx, top - 3)} fill="var(--color-ink-soft)" />
                  {!compact && (
                    <text x={roomRight ? cx + 8 : cx - 8} y={top + 4} textAnchor={roomRight ? "start" : "end"}
                      className="fill-ink-soft text-[10px] font-medium" stroke="white" strokeWidth={3} paintOrder="stroke">
                      Public holiday
                    </text>
                  )}
                </g>
              );
            })}
            {/* x axis: months */}
            {monthTicks.map(({ d, i }) => (
              <text key={d} x={x(i)} y={top + plotH + 14} className="num fill-muted text-[10px]">{day(d, false)}</text>
            ))}
            {/* incident lanes */}
            <text x={left} y={laneTop - 7} className="fill-muted text-[10px]">Incidents, on their dates</text>
            {shared.map((inc) => segment(inc, 0, "var(--color-shared)"))}
            {rows.map((items, r) => items.map((inc) => segment(inc, r + sharedRows, STATUS_COLOR[inc.status])))}
            {/* hover targets per day */}
            {values.map((_, i) => (
              <rect key={`h-${dates[i]}`} x={x(i)} y={top} width={band} height={plotH} fill="transparent"
                onMouseEnter={() => setHover(i)} />
            ))}
            {hover !== null && <line x1={x(hover) + band / 2} x2={x(hover) + band / 2} y1={top} y2={top + plotH}
              stroke="var(--color-ink)" strokeOpacity={0.25} pointerEvents="none" />}
          </svg>
        )}

        {hovered && hover !== null && (
          <div className="pointer-events-none absolute z-10 w-56 rounded-sm border border-rule bg-white px-3 py-2 text-xs shadow-sm"
            style={{ left: Math.min(Math.max(x(hover) - 112, 0), Math.max(width - 224, 0)), top: 0 }}>
            <p className="font-medium text-ink">{day(hovered.date)}</p>
            {holidayAt.has(hovered.date) && <p className="text-muted">Public holiday: {holidayAt.get(hovered.date)}</p>}
            <p className="num mt-1 flex justify-between"><span className="text-muted">{rate ? "Rejection rate" : "Transactions"}</span>{show(hoveredValue)}</p>
            <p className="num flex justify-between"><span className="text-muted">28-day reference</span>{show(hoveredRef)}</p>
            {hoveredRef !== null && hoveredValue !== null && (rate || hoveredRef > 0) && (
              <p className="num flex justify-between"><span className="text-muted">vs reference</span>
                {rate ? signedPoints((hoveredValue - hoveredRef) * 100) : signedPct(((hoveredValue - hoveredRef) / hoveredRef) * 100)}</p>
            )}
          </div>
        )}
        {hoverIncident && (
          <div className="pointer-events-none absolute bottom-0 right-0 z-10 max-w-xs rounded-sm border border-rule bg-white px-3 py-2 text-xs shadow-sm">
            <p className="font-medium text-ink">{hoverIncident.incident_id} · {typeLabel(hoverIncident.incident_type)}</p>
            <p className="num text-muted">{day(hoverIncident.start_date)} – {day(hoverIncident.end_date)} · {hoverIncident.status}</p>
            <p className="text-muted">{hoverIncident.merchant_ids}</p>
          </div>
        )}
      </div>
      <figcaption className="mt-3 flex flex-wrap items-center gap-x-5 gap-y-2 text-xs text-muted">
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-3 w-2 bg-ink-soft/45" />
          {rate ? "Daily rejection rate (declined ÷ all payments)" : "Daily transactions"}</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-0.5 w-4 bg-reference" />
          {rate ? "28-day reference (rejection rate of the previous 28 days)" : "28-day reference (mean of the previous 28 days)"}</span>
        {holidayAt.size > 0 && (
          <span className="flex items-center gap-1.5">
            <svg aria-hidden width="8" height="8" viewBox="0 0 8 8"><path d={diamond(4, 0)} fill="var(--color-ink-soft)" /></svg>
            Public holiday (activity is usually lower)
          </span>
        )}
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-2 w-4 rounded-[2px] bg-shared" />Possible shared incident</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-2 w-4 rounded-[2px] bg-active" />Active</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-2 w-4 rounded-[2px] bg-recovering" />Recovering</span>
        <span className="flex items-center gap-1.5"><span aria-hidden className="inline-block h-2 w-4 rounded-[2px] bg-resolved" />Resolved</span>
      </figcaption>
    </figure>
  );
}

/** Round axis steps (1, 2, 2.5 or 5 × a power of ten), at most four, for counts and for rates alike. */
function niceTicks(max: number): number[] {
  const step = Math.pow(10, Math.floor(Math.log10(max / 2)));
  const unit = [1, 2, 2.5, 5, 10].map((m) => m * step).find((s) => max / s <= 4) ?? step * 10;
  const ticks: number[] = [];
  for (let i = 0; i * unit <= max + 1e-12; i++) ticks.push(Number((i * unit).toPrecision(12)));
  return ticks;
}
