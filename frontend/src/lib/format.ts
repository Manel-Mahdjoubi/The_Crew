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
  // One incident type covers both surge checks (more payments, or larger payment amounts); see surgeKindLabel().
  MERCHANT_SURGE: "Volume or amount surge",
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

/**
 * A surge incident's precise kind, from its own flagged days' types: "Volume surge", "Amount surge", or
 * "Volume and amount surge" when the grouping holds both. Null for any other incident type.
 */
export function surgeKindLabel(incidentType: string | null | undefined, memberTypes: (string | null | undefined)[]): string | null {
  if (incidentType !== "MERCHANT_SURGE") return null;
  const volume = memberTypes.includes("ATYPICAL_SURGE");
  const amount = memberTypes.includes("SPIKE_AMOUNT");
  if (volume && amount) return "Volume and amount surge";
  if (amount) return TYPE_LABELS.SPIKE_AMOUNT;
  if (volume) return TYPE_LABELS.ATYPICAL_SURGE;
  return null;
}

// The detector's five checks, by the names the desk uses on screen. Their codes (S1–S5) stay internal:
// they are the values of the `signal` field and of the "Found by" filter, never shown as text.
const CHECKS: Record<string, string> = {
  S1: "activity-drop",
  S2: "surge",
  S3: "rejection",
  S4: "no-activity",
  S5: "overall-pattern",
};
export const SIGNALS = Object.keys(CHECKS);

/** "S3" -> "Rejection check" (or "rejection check" inside a sentence). */
export function signalLabel(s: string | null | undefined, inSentence = false): string {
  if (!s) return NA;
  const name = CHECKS[s] ? `${CHECKS[s]} check` : s;
  return inSentence ? name : name[0].toUpperCase() + name.slice(1);
}

/** "S2; S5" -> "the surge check and the overall-pattern check". */
export function signalsLabel(list: string | null | undefined): string {
  const names = (list ?? "").split(/[;,|]/).map((s) => s.trim()).filter(Boolean).map((s) => `the ${signalLabel(s, true)}`);
  if (!names.length) return NA;
  return names.length === 1 ? names[0] : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * Texts written by the pipeline name the checks by code: "an unusual surge in activity (S2)", "the S5 detection".
 * On screen, a code in brackets is dropped (the words before it already say what it is) and any other code
 * becomes the check's name. Nothing else in the text changes.
 */
export function plainText(text: string | null | undefined): string {
  if (!text) return text ?? "";
  return text
    .replace(/\s*\(S[1-5](?:\s*[-–]\s*S[1-5])?(?:\s*[,;]\s*S[1-5](?:\s*[-–]\s*S[1-5])?)*\)/g, "")
    // "(S2/SPIKE_AMOUNT)": a check code with the type it reported; the sentence already names both.
    .replace(/\s*\(S[1-5]\/[A-Z_]+\)/g, "")
    // "(merchant_own_28d_median_weekday_adjusted)": a reference method name, said in words.
    .replace(/\(([a-z0-9_]+)\)/g, (whole, method: string) => (REFERENCE_LABELS[method] ? `(${REFERENCE_LABELS[method]})` : whole))
    // "median_amount 21,276.58": an indicator column name before its value, said in words.
    .replace(/\b([a-z]+(?:_[a-z]+)+)(?= -?\d)/g, (whole, name: string) => (INDICATOR_LABELS[name] ? INDICATOR_LABELS[name].toLowerCase() : whole))
    .replace(/\bS([1-5])\b/g, (_, n: string) => CHECKS[`S${n}`]);
}

// How a reference value was computed (the `reference_method` written by the detector and by E4), in words.
// Unknown methods are shown unchanged rather than guessed.
const REFERENCE_LABELS: Record<string, string> = {
  merchant_own_28d_median: "its median over the previous 28 days",
  merchant_own_28d_median_weekday_adjusted: "its median over the previous 28 days, adjusted for the day of the week",
  merchant_own_28d_median_holiday_adjusted: "its median over the previous 28 days, adjusted for the public holiday",
  merchant_own_28d_median_weekday_holiday_adjusted:
    "its median over the previous 28 days, adjusted for the day of the week and the public holiday",
  merchant_own_28d_median_of_median_amount: "its usual median transaction amount over the previous 28 days",
  merchant_own_28d_declined_share: "its share of declined payments over the previous 28 days",
  merchant_28d_history: "its average over the previous 28 days",
  merchant_expanding_history: "its average over all its earlier days",
  category_fallback: "the average of its merchant category",
  hist_rejection_rate_28d: "its rejection rate over the previous 28 days",
  hist_mean_total_amount_28d: "its average daily amount over the previous 28 days",
  channel_previous_28_days: "the channel's rejection rate over the previous 28 days",
  sum_of_merchant_28d_baselines: "the sum of the merchants' 28-day averages",
  s5_display_metric_reference: "the displayed figure's usual level",
};
/** "merchant_own_28d_declined_share" -> "Its share of declined payments over the previous 28 days". */
export function referenceLabel(method: string | null | undefined): string {
  if (!method) return NA;
  const label = REFERENCE_LABELS[method];
  return label ? label[0].toUpperCase() + label.slice(1) : method;
}

const INDICATOR_LABELS: Record<string, string> = {
  transaction_count: "Transactions",
  total_amount: "Total amount",
  median_amount: "Median transaction amount",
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
  if (indicator === "total_amount" || indicator === "median_amount") return amount(v);
  return decimal(v, Number.isInteger(v) ? 0 : 1);
}
