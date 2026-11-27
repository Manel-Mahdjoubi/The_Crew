// Response types, copied field for field from the backend's Pydantic models:
// backend/api/schemas.py, schemas_anomalies.py and schemas_incidents.py.
// `null` means "undefined or unknown" (never 0). Do not add fields that the API does not return.

export interface Period {
  start_date: string;
  end_date: string;
}

export interface Activity {
  transaction_count: number;
  accepted_count: number;
  declined_count: number;
  cancelled_count: number;
  refunded_count: number;
  rejection_rate: number | null;
  cancellation_rate: number | null;
  refund_rate: number | null;
  total_amount: number | null;
  accepted_amount: number;
  missing_amount_count: number;
}

export interface AppliedFilters {
  merchant_id: string | null;
  start_date: string | null;
  end_date: string | null;
  category: string | null;
  channel: string | null;
}

/** A public holiday inside the dataset's date range (from the cited calendar used by the forecast). */
export interface Holiday {
  date: string;
  name: string;
}

export interface FilterOptions {
  merchants: { merchant_id: string; merchant_category: string }[];
  categories: string[];
  channels: string[];
  statuses: string[];
  date_range: Period;
  periods: Record<"train" | "test", Period>;
  holidays: Holiday[];
}

export interface Kpis extends Activity {
  monitored_merchants: number;
  active_merchants: number;
  days: number;
  merchant_days: number;
  zero_activity_merchant_days: number;
}

export interface DailyPoint extends Activity {
  date: string;
  active_merchants: number;
  monitored_merchants: number;
}

export interface ChannelBreakdown extends Activity {
  share: number;
  payment_channel: string;
}

export interface CategoryBreakdown extends Activity {
  share: number;
  merchant_category: string;
}

export interface StatusBreakdown {
  transaction_status: string;
  transaction_count: number;
  share: number;
  total_amount: number | null;
}

export interface Change {
  previous: number;
  change_pct?: number | null;
  difference_points?: number;
}

export interface Dashboard {
  filters: AppliedFilters;
  period: Period;
  kpis: Kpis;
  previous_period: { period: Period; changes: Record<string, Change | null> } | null;
  daily: DailyPoint[];
  by_channel: ChannelBreakdown[];
  by_category: CategoryBreakdown[];
  by_status: StatusBreakdown[];
}

export interface MerchantSummary extends Activity {
  merchant_id: string;
  merchant_category: string;
  first_seen_date: string;
  has_training_history: number;
  monitored_days: number;
  active_days: number;
  zero_activity_days: number;
  last_activity_date: string | null;
  avg_daily_transactions: number;
}

export interface MerchantDay extends Activity {
  date: string;
  day_of_week: string;
  is_weekend: number;
  split: string;
  hist_mean_count_28d: number | null;
  hist_median_count_28d: number | null;
  same_weekday_mean_count: number | null;
  hist_rejection_rate_28d: number | null;
  hist_mean_total_amount_28d: number | null;
  // The API also returns a distinct-card count; the interface never reads or displays it.
}

export interface MerchantDetail {
  merchant: MerchantSummary;
  filters: AppliedFilters;
  references_note: string;
  daily: MerchantDay[];
  by_channel: ChannelBreakdown[];
  by_status: StatusBreakdown[];
}

export interface Transaction {
  transaction_id: string;
  merchant_id: string;
  transaction_date: string;
  date: string;
  amount: number | null;
  amount_is_missing: number;
  amount_is_zero: number;
  amount_is_negative: number;
  payment_channel: string;
  transaction_status: string;
  merchant_category: string;
}

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface Anomaly {
  merchant_id: string;
  merchant_category: string;
  date: string;
  split: string;
  anomaly_score: number;
  is_anomaly: number;
  criticality: string;
  signal: string | null;
  anomaly_type: string;
  indicator: string | null;
  observed_value: number | null;
  reference_value: number | null;
  reference_method: string | null;
  deviation_pct: number | null;
  contributing_factors: string | null;
  explanation: string | null;
}

export interface Incident {
  incident_id: string;
  scope: "shared" | "merchant";
  incident_type: string;
  split: string;
  start_date: string;
  end_date: string;
  days: number;
  merchant_count: number;
  merchant_ids: string;
  channels: string | null;
  categories: string | null;
  signals: string | null;
  anomaly_count: number;
  max_anomaly_score: number;
  evidence_scope: string | null;
  evidence_indicator: string | null;
  evidence_observed: number | null;
  evidence_reference: number | null;
  reference_method: string | null;
  evidence_zscore: number | null;
  affected_merchants_on_channel: number;
  low_history: number;
  grouping_reason: string | null;
  status: "detected" | "active" | "recovering" | "resolved";
  status_as_of: string;
  status_reason: string | null;
  recovery_indicator: string | null;
  frozen_reference: number | null;
  estimated_affected_transactions: number | null;
  estimate_basis: string | null;
  impact: number;
  urgency: number;
  confidence: number;
  actionability: number;
  priority_score: number;
  priority_rank: number;
  suggested_owner: string | null;
  suggested_action: string | null;
  priority_reason: string | null;
}

export interface IncidentMember {
  merchant_id: string;
  date: string;
  signal: string;
  role: "seed" | "supporting";
  anomaly_score: number;
  merchant_category: string | null;
  is_anomaly: number | null;
  criticality: string | null;
  anomaly_type: string | null;
  indicator: string | null;
  observed_value: number | null;
  reference_value: number | null;
  reference_method: string | null;
  deviation_pct: number | null;
  contributing_factors: string | null;
  explanation: string | null;
}

export interface IncidentDetail extends Incident {
  members: IncidentMember[];
  note: string;
}

export type NotedPage<T> = Page<T> & { note: string };

// --- Email alerts: GET /api/alerts/email/status, POST /api/incidents/{id}/email-alert -------
// Copied from backend/api/routes/alerts.py. Never contains the API key or full addresses.

export interface EmailStatus {
  configured: boolean;
  message: string;
  missing: string[];
  problems: string[];
  recipients: string[];   // masked, e.g. a***@example.com
  auto_send: boolean;
  provider: string;
}

export interface EmailSent {
  status: "sent";
  incident_id: string;
  severity: string;
  recipients: string[];   // masked
  provider_id: string;
  sent_at: string;
  historical: boolean;
}

// --- Forecast (extension E1): GET /api/forecast* ------------------------------------------
// Copied from backend/api/schemas_forecast.py.

export interface ForecastBand {
  date: string;
  day_of_week: string;
  horizon: number;
  is_holiday: number;
  holiday: string | null;
  forecast_count: number;
  lower_80: number;
  upper_80: number;
  lower_95: number;
  upper_95: number;
  forecast_amount: number | null;
  amount_lower_80: number | null;
  amount_upper_80: number | null;
  alerts: string | null;
  alert_message: string | null;
}

export interface NetworkForecastDay extends ForecastBand {
  merchants: number;
}

export interface MerchantForecastDay extends ForecastBand {
  normal_level: number;
}

export interface MerchantForecast {
  merchant_id: string;
  merchant_category: string;
  history_days: number;
  normal_days: number;
  expected_transactions_7d: number;
  expected_amount_7d: number | null;
  alerts: string[];
  alert_message: string | null;
  days: MerchantForecastDay[];
}

export interface ForecastModelInfo {
  chosen_method: string;
  selection_rule: string;
  backtest_origins: string[];
  detector_output_available: boolean;
  detector_flags_used: boolean;
  weekday_factors: Record<string, number>;
  holiday_factor: number;
  holiday_days_seen: number;
  network_dispersion: number | null;
  candidate_wape_normal_days: Record<string, number>;
  excluded_merchant_days: Record<string, number>;
}

export interface ForecastOverview {
  available: boolean;
  origin: string | null;
  horizon_days: number | null;
  method: string | null;
  network: NetworkForecastDay[];
  expected_transactions_total: number | null;
  expected_amount_total: number | null;
  model: ForecastModelInfo | null;
  merchants_with_alerts: number;
  alert_counts: Record<string, number>;
  note: string;
}

export interface BacktestRow {
  method: string;
  scope: "merchant" | "network";
  subset: string;
  horizon: string;
  n: number;
  mae: number | null;
  wape: number | null;
  bias: number | null;
  coverage_80: number | null;
  coverage_95: number | null;
  width_80: number | null;
}

export interface BacktestPage {
  items: BacktestRow[];
  total: number;
  chosen_method: string | null;
  selection_rule: string | null;
  backtest_origins: string[];
  note: string;
}
