// Labels for the forecast (extension E1): alert codes and method names in plain words.
import { count } from "./format";

const ALERT_LABELS: Record<string, string> = {
  expected_peak: "Expected peak",
  possible_record: "Possible record day",
  expected_drop: "Expected drop",
  inactive_at_origin: "Inactive now",
  low_history: "Little history",
  holiday_unmodelled: "Holiday not modelled",
  calendar_incomplete: "Calendar incomplete",
};

export const alertLabel = (code: string) => ALERT_LABELS[code] ?? code;

export const alertCodes = (alerts: string | null | undefined) =>
  (alerts ?? "").split(";").map((c) => c.trim()).filter(Boolean);

const METHOD_LABELS: Record<string, string> = {
  gamma_poisson_all_no_detector: "Gamma-Poisson, all history (detector flags not used)",
  gamma_poisson_all: "Gamma-Poisson, all history (detector flags used)",
  gamma_poisson_56d: "Gamma-Poisson, last 56 days",
  gamma_poisson_28d: "Gamma-Poisson, last 28 days",
  gamma_poisson_14d: "Gamma-Poisson, last 14 days",
  gamma_poisson_all_no_exclusion: "Gamma-Poisson, anomalous days not removed",
  gradient_boosting: "Gradient boosting (machine learning)",
  weekday_mean_4: "Baseline: mean of the last 4 same weekdays",
  seasonal_naive: "Baseline: same weekday last week",
};

export const methodLabel = (method: string | null | undefined) => (method ? METHOD_LABELS[method] ?? method : "n/a");

/** "484–548" */
export const range = (low: number, high: number) => `${count(low)}–${count(high)}`;
