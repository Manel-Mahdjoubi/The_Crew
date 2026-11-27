// The only module that talks to the backend. Every request goes through `request()`.
import type {
  Anomaly, BacktestPage, Dashboard, EmailSent, EmailStatus, FilterOptions, ForecastOverview, Incident, IncidentDetail,
  MerchantDetail, MerchantForecast, MerchantSummary, NotedPage, Page, Transaction,
} from "./types";

// One place for the backend address. Default: explicit IPv4, because uvicorn listens on 127.0.0.1 by default
// while "localhost" can resolve to IPv6 (::1) first, where nothing is listening.
export const API_BASE_URL = ((import.meta.env.VITE_API_BASE_URL as string | undefined)?.trim() || "http://127.0.0.1:8000")
  .replace(/\/+$/, "");

/** How to start the backend; shown whenever it cannot be reached. */
export const START_BACKEND = "From the repository root: uvicorn backend.api.main:app --reload --reload-dir backend";

const TIMEOUT_MS = 20_000; // a request never stays pending forever

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

type Params = Record<string, string | number | undefined | null>;

function query(params: Params): string {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

/** status 0 = no HTTP response at all (not running, unreachable, blocked by CORS, or timed out). */
export const isConnectionError = (error: unknown) => error instanceof ApiError && error.status === 0;

async function request<T>(path: string, params: Params = {}, method: "GET" | "POST" = "GET",
  headers: Record<string, string> = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}${query(params)}`, { method, headers, signal: AbortSignal.timeout(TIMEOUT_MS) });
  } catch (error) {
    if (error instanceof DOMException && error.name === "TimeoutError") {
      throw new ApiError(0, `The API at ${API_BASE_URL} did not answer within ${TIMEOUT_MS / 1000} seconds.`);
    }
    throw new ApiError(0, `The API at ${API_BASE_URL} cannot be reached: it is not running, or the request was blocked. ${START_BACKEND}`);
  }
  if (!response.ok) {
    let detail = `Request failed with HTTP ${response.status}`;
    try {
      const body = await response.json();
      if (body && typeof body.detail === "string") detail = body.detail;
    } catch {
      /* keep the generic message */
    }
    throw new ApiError(response.status, detail);
  }
  return response.json() as Promise<T>;
}

export interface CommonFilters {
  merchant_id?: string;
  start_date?: string;
  end_date?: string;
  category?: string;
  channel?: string;
}

export const api = {
  health: () => request<{ status: string; files: Record<string, number>; date_range: { start_date: string; end_date: string } }>("/api/health"),

  filters: () => request<FilterOptions>("/api/filters"),

  dashboard: (f: CommonFilters = {}) => request<Dashboard>("/api/dashboard", { ...f }),

  merchants: (f: CommonFilters & { sort_by?: string; order?: "asc" | "desc" } = {}) =>
    request<{ items: MerchantSummary[]; total: number }>("/api/merchants", { ...f }),

  merchant: (id: string, f: { start_date?: string; end_date?: string; channel?: string } = {}) =>
    request<MerchantDetail>(`/api/merchants/${encodeURIComponent(id)}`, { ...f }),

  transactions: (f: CommonFilters & { status?: string; limit?: number; offset?: number; order?: "asc" | "desc" } = {}) =>
    request<Page<Transaction>>("/api/transactions", { ...f }),

  anomalies: (f: {
    merchant_id?: string; start_date?: string; end_date?: string; category?: string;
    split?: string; is_anomaly?: string; signal?: string; anomaly_type?: string; criticality?: string;
    min_score?: number; sort_by?: string; order?: string; limit?: number; offset?: number;
  } = {}) => request<NotedPage<Anomaly>>("/api/anomalies", { ...f }),

  anomaly: (merchantId: string, date: string) =>
    request<Anomaly>(`/api/anomalies/${encodeURIComponent(merchantId)}/${encodeURIComponent(date)}`),

  incidents: (f: {
    split?: string; status?: string; scope?: string; incident_type?: string; min_priority?: number;
    merchant_id?: string; start_date?: string; end_date?: string; sort_by?: string; order?: string;
    limit?: number; offset?: number;
  } = {}) => request<NotedPage<Incident>>("/api/incidents", { ...f }),

  incident: (id: string) => request<IncidentDetail>(`/api/incidents/${encodeURIComponent(id)}`),

  forecast: () => request<ForecastOverview>("/api/forecast"),

  forecastMerchants: (f: { merchant_id?: string; category?: string; alert?: string; sort_by?: string; order?: "asc" | "desc" } = {}) =>
    request<{ items: MerchantForecast[]; total: number; note: string }>("/api/forecast/merchants", { ...f }),

  forecastMerchant: (id: string) => request<MerchantForecast>(`/api/forecast/merchants/${encodeURIComponent(id)}`),

  forecastBacktest: (f: { scope?: string; subset?: string; horizon?: string; method?: string } = {}) =>
    request<BacktestPage>("/api/forecast/backtest", { ...f }),

  // Email alerts: the server holds the provider key and the administrator recipients;
  // the request carries no address, so the browser can never choose who receives an email.
  emailStatus: () => request<EmailStatus>("/api/alerts/email/status"),
  // The custom header makes browsers run a CORS preflight, so other websites cannot trigger a send.
  sendIncidentEmail: (id: string) =>
    request<EmailSent>(`/api/incidents/${encodeURIComponent(id)}/email-alert`, {}, "POST",
      { "X-SATIM-Action": "send-email-alert" }),
};

/** The rendered alert email, served by the backend without sending anything. */
export const emailPreviewUrl = (id: string) => `${API_BASE_URL}/api/incidents/${encodeURIComponent(id)}/email-alert/preview`;
