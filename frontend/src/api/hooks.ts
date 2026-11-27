// TanStack Query wrappers around the API client. Components never call fetch directly.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { api, type CommonFilters } from "./client";

type Args<F extends (...a: never[]) => unknown> = Parameters<F>;

export const useFilterOptions = () =>
  useQuery({ queryKey: ["filters"], queryFn: api.filters, staleTime: Infinity });

export const useDashboard = (f: CommonFilters, enabled = true) =>
  useQuery({ queryKey: ["dashboard", f], queryFn: () => api.dashboard(f), enabled });

export const useMerchants = (f: Args<typeof api.merchants>[0], enabled = true) =>
  useQuery({ queryKey: ["merchants", f], queryFn: () => api.merchants(f), enabled, placeholderData: keepPreviousData });

export const useMerchant = (id: string, f: Args<typeof api.merchant>[1], enabled = true) =>
  useQuery({ queryKey: ["merchant", id, f], queryFn: () => api.merchant(id, f), enabled, placeholderData: keepPreviousData });

export const useTransactions = (f: Args<typeof api.transactions>[0], enabled = true) =>
  useQuery({ queryKey: ["transactions", f], queryFn: () => api.transactions(f), enabled, placeholderData: keepPreviousData });

export const useAnomalies = (f: Args<typeof api.anomalies>[0], enabled = true) =>
  useQuery({ queryKey: ["anomalies", f], queryFn: () => api.anomalies(f), enabled, placeholderData: keepPreviousData });

export const useAnomaly = (merchantId: string, date: string) =>
  useQuery({ queryKey: ["anomaly", merchantId, date], queryFn: () => api.anomaly(merchantId, date) });

export const useIncidents = (f: Args<typeof api.incidents>[0], enabled = true) =>
  useQuery({ queryKey: ["incidents", f], queryFn: () => api.incidents(f), enabled, placeholderData: keepPreviousData });

export const useIncident = (id: string) =>
  useQuery({ queryKey: ["incident", id], queryFn: () => api.incident(id) });

export const useForecast = () =>
  useQuery({ queryKey: ["forecast"], queryFn: api.forecast });

export const useForecastMerchants = (f: Args<typeof api.forecastMerchants>[0], enabled = true) =>
  useQuery({ queryKey: ["forecast-merchants", f], queryFn: () => api.forecastMerchants(f), enabled, placeholderData: keepPreviousData });

export const useForecastMerchant = (id: string) =>
  useQuery({ queryKey: ["forecast-merchant", id], queryFn: () => api.forecastMerchant(id) });

export const useForecastBacktest = (f: Args<typeof api.forecastBacktest>[0]) =>
  useQuery({ queryKey: ["forecast-backtest", f], queryFn: () => api.forecastBacktest(f) });

/** The two periods of the dataset, plus the last data day, from /api/filters. */
export function usePeriods() {
  const { data, ...rest } = useFilterOptions();
  return {
    ...rest,
    options: data,
    test: data?.periods.test,
    train: data?.periods.train,
    lastDay: data?.date_range.end_date,
  };
}
