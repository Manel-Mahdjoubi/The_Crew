// Operator notifications, derived from the detector's incidents (E4 grouping, E3 status).
// Pure functions only (no React, no browser APIs), so they can be tested on their own.
//
// One incident = one notification. E4 already merges the flagged days of one episode and the
// merchants of a possible shared incident, so this is the de-duplicated unit of "one event".
// Nothing here invents a metric: severity is the detector's criticality, dates and values are
// the incident's own, and the status is E3's status on the last data day (no status history exists).
import type { Anomaly, Incident } from "../api/types";
import { indicatorLabel, indicatorValue } from "./format";

export type Severity = "critical" | "high" | "medium" | "low";
export const SEVERITIES: Severity[] = ["critical", "high", "medium", "low"];

export type NotificationKind = "interruption" | "rejection" | "volume" | "shared" | "atypical";

/** Incident types that produce a notification. MERCHANT_ATYPICAL (S5 only) is included as an
 * informational notification: E4 keeps only S5 incidents with enough history, but marks them
 * "lower confidence", and their displayed indicator is not necessarily what the S5 model used. */
const KIND_BY_TYPE: Record<string, Exclude<NotificationKind, "shared">> = {
  MERCHANT_INTERRUPTION: "interruption",
  MERCHANT_REJECTION: "rejection",
  CHANNEL_REJECTION: "rejection",
  MERCHANT_SURGE: "volume",
  MERCHANT_ACTIVITY_DROP: "volume",
  CATEGORY_ACTIVITY_LOSS: "volume",
  MERCHANT_ATYPICAL: "atypical",
};
export const NOTIFIED_TYPES = Object.keys(KIND_BY_TYPE);
export const INFORMATIONAL_TYPES = ["MERCHANT_ATYPICAL"];

export const KIND_LABELS: Record<NotificationKind, string> = {
  interruption: "Merchant interruption",
  rejection: "High rejection rate",
  volume: "Unusual transaction volume",
  shared: "Possible shared incident",
  atypical: "Atypical activity pattern",
};

export interface OpsNotification {
  /** Stable across pipeline reruns: built from the incident's content, not its INC number,
   * because incident IDs are a gap-free sequence that is renumbered when outputs change. */
  id: string;
  kind: NotificationKind;
  /** Informational (lower-confidence) notifications carry no severity level. */
  informational: boolean;
  severity: Severity | null;
  incidentId: string;
  incidentType: string;
  split: string;
  startDate: string;
  endDate: string;
  days: number;
  merchantIds: string[];
  status: Incident["status"];
  statusAsOf: string;
  priorityRank: number;
  title: string;
  detail: string | null;
  href: string;
}

const merchantsOf = (i: Incident) =>
  i.merchant_ids.split(";").map((m) => m.trim()).filter(Boolean).sort();

export function notificationId(i: Incident): string {
  return ["inc", i.split, i.incident_type, i.scope, merchantsOf(i).join("+"), i.start_date].join(":");
}

const isSeverity = (v: string | null | undefined): v is Severity => SEVERITIES.includes(v as Severity);

/** The detector's criticality of the flagged day that sets the incident's max_anomaly_score
 * (E4 takes that maximum from seed members, D-023). Null when no such day is found. */
function severityOf(i: Incident, merchants: string[], flagged: Anomaly[]): Severity | null {
  const match = flagged.find((a) => a.is_anomaly === 1 && merchants.includes(a.merchant_id)
    && a.date >= i.start_date && a.date <= i.end_date && Math.abs(a.anomaly_score - i.max_anomaly_score) < 0.005);
  return match && isSeverity(match.criticality) ? match.criticality : null;
}

function describe(i: Incident, kind: NotificationKind, merchants: string[]) {
  const who = merchants.length === 1 ? merchants[0] : `${merchants.length} merchants`;
  if (kind === "atypical") {
    // No "X vs usual Y": E4 states its displayed indicator is not necessarily what S5 used.
    return {
      title: `${KIND_LABELS.atypical}: ${who}`,
      detail: "The overall daily pattern was unusual for this merchant, but no single indicator crossed its alert threshold. Lower confidence; for information.",
    };
  }
  let title: string;
  if (kind === "shared") {
    const what = i.incident_type === "CHANNEL_REJECTION" ? `${i.channels ?? "Channel"} rejections`
      : i.incident_type === "CATEGORY_ACTIVITY_LOSS" ? `${i.categories ?? "Category"} activity loss` : "Related anomalies";
    title = `${KIND_LABELS.shared}: ${what} across ${who}`;
  } else {
    const suffix = i.incident_type === "MERCHANT_SURGE" ? " (surge)" : i.incident_type === "MERCHANT_ACTIVITY_DROP" ? " (drop)" : "";
    title = `${KIND_LABELS[kind]}: ${who}${suffix}`;
  }
  const ind = i.evidence_indicator;
  const detail = ind && i.evidence_observed !== null
    ? `${indicatorLabel(ind)} ${indicatorValue(ind, i.evidence_observed)}`
      + (i.evidence_reference !== null ? ` vs usual ${indicatorValue(ind, i.evidence_reference)}` : "")
    : null;
  return { title, detail };
}

/** One notification per notified incident, newest first. Duplicate inputs collapse to one. */
export function buildNotifications(incidents: Incident[], flaggedAnomalies: Anomaly[]): OpsNotification[] {
  const byId = new Map<string, OpsNotification>();
  for (const i of incidents) {
    const base = KIND_BY_TYPE[i.incident_type];
    if (!base) continue;
    const id = notificationId(i);
    if (byId.has(id)) continue;
    const kind: NotificationKind = i.scope === "shared" ? "shared" : base;
    const merchants = merchantsOf(i);
    const informational = INFORMATIONAL_TYPES.includes(i.incident_type);
    byId.set(id, {
      id, kind, informational,
      severity: informational ? null : severityOf(i, merchants, flaggedAnomalies),
      incidentId: i.incident_id, incidentType: i.incident_type, split: i.split,
      startDate: i.start_date, endDate: i.end_date, days: i.days, merchantIds: merchants,
      status: i.status, statusAsOf: i.status_as_of, priorityRank: i.priority_rank,
      ...describe(i, kind, merchants),
      href: `/incidents/${encodeURIComponent(i.incident_id)}`,
    });
  }
  return [...byId.values()].sort((a, b) =>
    b.endDate.localeCompare(a.endDate) || a.priorityRank - b.priorityRank || a.id.localeCompare(b.id));
}
