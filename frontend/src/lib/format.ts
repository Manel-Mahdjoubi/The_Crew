// Display helpers. Missing values always read "n/a", never 0.
export const NA = "n/a";

const isMissing = (v: unknown): v is null | undefined => v === null || v === undefined || (typeof v === "number" && Number.isNaN(v));

export function count(v: number | null | undefined): string {
  return isMissing(v) ? NA : Math.round(v).toLocaleString("en-GB");
}

export function decimal(v: number | null | undefined, digits = 1): string {
  return isMissing(v) ? NA : v.toLocaleString("en-GB", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** A fraction (0.0357) shown as a percentage ("3.6%"). */
export function pct(v: number | null | undefined, digits = 1): string {
  return isMissing(v) ? NA : `${(v * 100).toFixed(digits)}%`;
}

/** Amounts: the dataset does not state a currency, so none is shown. */
export function amount(v: number | null | undefined): string {
  if (isMissing(v)) return NA;
  if (Math.abs(v) >= 1e6) return `${(v / 1e6).toLocaleString("en-GB", { minimumFractionDigits: 1, maximumFractionDigits: 1 })} M`;
  return v.toLocaleString("en-GB", { maximumFractionDigits: 0 });
}

export function signedPct(v: number | null | undefined, digits = 1): string {
  if (isMissing(v)) return NA;
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(digits)}%`;
}

export function signedPoints(v: number | null | undefined): string {
  if (isMissing(v)) return NA;
  return `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(2)} pts`;
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-11-13" -> "13 Nov 2026" (dates are plain calendar days; no time zone involved). */
export function day(iso: string | null | undefined, withYear = true): string {
  if (!iso) return NA;
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  if (!y || !m || !d) return iso;
  return withYear ? `${d} ${MONTHS[m - 1]} ${y}` : `${d} ${MONTHS[m - 1]}`;
}

export function dayRange(start: string, end: string): string {
  if (start === end) return day(start);
  const [ys, ms] = start.split("-");
  const [ye, me] = end.split("-");
  if (ys === ye && ms === me) return `${Number(start.slice(8, 10))}–${day(end)}`;
  if (ys === ye) return `${day(start, false)} – ${day(end)}`;
  return `${day(start)} – ${day(end)}`;
}

export function addDays(iso: string, n: number): string {
  const date = new Date(`${iso}T00:00:00Z`);
  date.setUTCDate(date.getUTCDate() + n);
  return date.toISOString().slice(0, 10);
}

const TYPE_LABELS: Record<string, string> = {
  CHANNEL_REJECTION: "Channel rejection",
  CATEGORY_ACTIVITY_LOSS: "Category activity loss",
  MERCHANT_INTERRUPTION: "Interruption",
  MERCHANT_ACTIVITY_DROP: "Activity drop",
  MERCHANT_REJECTION: "Rejection increase",
  MERCHANT_SURGE: "Activity surge",
  MERCHANT_ATYPICAL: "Atypical pattern",
  INTERRUPTION: "Interruption",
  DROP_VOLUME: "Activity drop",
  SPIKE_DECLINED: "Rejection increase",
  ATYPICAL_SURGE: "Volume surge",
  SPIKE_AMOUNT: "Amount surge",
  ATYPICAL_PATTERN: "Atypical pattern",
  NORMAL: "Normal",
};
export const typeLabel = (t: string | null | undefined) => (t ? TYPE_LABELS[t] ?? t : NA);

const SIGNAL_LABELS: Record<string, string> = {
  S1: "S1 · activity drop",
  S2: "S2 · surge",
  S3: "S3 · rejection increase",
  S4: "S4 · interruption",
  S5: "S5 · atypical vs own history",
};
export const signalLabel = (s: string | null | undefined) => (s ? SIGNAL_LABELS[s] ?? s : NA);

const INDICATOR_LABELS: Record<string, string> = {
  transaction_count: "Transactions",
  total_amount: "Total amount",
  rejection_rate: "Rejection rate",
  channel_rejection_rate: "Channel rejection rate",
  category_transaction_count: "Category transactions",
  member_transaction_count: "Members' transactions",
  model_flag: "Model flag",
};
export const indicatorLabel = (i: string | null | undefined) => (i ? INDICATOR_LABELS[i] ?? i : NA);

/** Format an indicator value with the right unit. */
export function indicatorValue(indicator: string | null | undefined, v: number | null | undefined): string {
  if (isMissing(v)) return NA;
  if (indicator && indicator.includes("rate")) return pct(v, 1);
  if (indicator === "total_amount") return amount(v);
  return decimal(v, Number.isInteger(v) ? 0 : 1);
}
