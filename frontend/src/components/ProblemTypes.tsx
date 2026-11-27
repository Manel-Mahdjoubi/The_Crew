// "Types of problems": the evaluation period's incidents counted by type, as ranked bars (one neutral hue:
// the length carries the count). Counted by incident, not by flagged day, so one event that hits many
// merchants on the same day counts once; its flagged days are shown next to it.
import { Link } from "react-router";
import type { Incident } from "../api/types";
import { typeLabel } from "../lib/format";
import { Empty, SharedTag } from "./ui";

export interface ProblemType {
  type: string;
  incidents: number;
  flaggedDays: number;
  shared: boolean;
}

/** Incidents grouped by type: most incidents first, then most flagged days, then by name. */
export function problemTypes(incidents: Incident[]): ProblemType[] {
  const byType = new Map<string, ProblemType>();
  for (const i of incidents) {
    const row = byType.get(i.incident_type) ?? { type: i.incident_type, incidents: 0, flaggedDays: 0, shared: false };
    row.incidents += 1;
    row.flaggedDays += i.anomaly_count;
    row.shared ||= i.scope === "shared";
    byType.set(i.incident_type, row);
  }
  return [...byType.values()].sort((a, b) =>
    b.incidents - a.incidents || b.flaggedDays - a.flaggedDays || typeLabel(a.type).localeCompare(typeLabel(b.type)));
}

const plural = (n: number, one: string, many: string) => `${n} ${n === 1 ? one : many}`;

export function ProblemTypes({ incidents }: { incidents: Incident[] }) {
  const rows = problemTypes(incidents);
  if (!rows.length) return <Empty title="No incidents in the evaluation period" />;
  const max = rows[0].incidents;
  return (
    <>
      <ol className="-mx-2 space-y-1" aria-label="Incidents by type, most frequent first">
        {rows.map((r) => (
          <li key={r.type}>
            <Link to={`/incidents?incident_type=${r.type}`}
              aria-label={`${typeLabel(r.type)}: ${plural(r.incidents, "incident", "incidents")}, ${plural(r.flaggedDays, "flagged merchant-day", "flagged merchant-days")}. Open these incidents.`}
              className="group block rounded-sm px-2 py-1.5 hover:bg-ledger focus-visible:bg-ledger">
              <span className="mb-1 flex items-baseline justify-between gap-3 text-[0.8125rem]">
                <span className="flex min-w-0 items-center gap-1.5">
                  <span className="truncate text-ink group-hover:underline">{typeLabel(r.type)}</span>
                  {r.shared && <SharedTag />}
                </span>
                <span className="num shrink-0 text-muted">
                  <span className="font-semibold text-ink">{r.incidents}</span> · {plural(r.flaggedDays, "day", "days")}
                </span>
              </span>
              <span className="block h-2 w-full rounded-full bg-rule-soft" aria-hidden>
                <span className="block h-2 rounded-full bg-ink-soft" style={{ width: `${(r.incidents / max) * 100}%` }} />
              </span>
            </Link>
          </li>
        ))}
      </ol>
      <p className="mt-3 border-t border-rule-soft pt-3 text-xs leading-relaxed text-muted">
        Bold: incidents of that type. Days: the flagged merchant-days behind them. A shared incident counts once even
        when it covers several merchants. Open a row to see those incidents.
      </p>
    </>
  );
}
