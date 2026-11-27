// "Next 7 days" panel on a merchant page: the merchant's forecast after its recent activity.
import { useEffect } from "react";
import { Link, useLocation } from "react-router";
import { ApiError } from "../api/client";
import { useForecast, useForecastMerchant, useMerchant, usePeriods } from "../api/hooks";
import { addDays, amount, count, day } from "../lib/format";
import { range } from "../lib/forecast";
import { AlertChip } from "./AlertChip";
import { ForecastChart, forecastPoints } from "./ForecastChart";
import { Empty, ErrorState, Loading, Note, Panel } from "./ui";

const HISTORY_DAYS = 28;

export function MerchantForecast({ merchantId }: { merchantId: string }) {
  const overview = useForecast();
  const forecast = useForecastMerchant(merchantId);
  const origin = overview.data?.origin ?? undefined;
  // The recent history is asked for at once, ending on the dataset's last day (already loaded by every page),
  // instead of waiting for the forecast's origin: both requests run side by side. Days after the origin, if
  // the forecast is older than the data, are left out when drawing.
  const { lastDay } = usePeriods();
  const history = useMerchant(merchantId, { start_date: lastDay ? addDays(lastDay, -(HISTORY_DAYS - 1)) : undefined, end_date: lastDay },
    Boolean(lastDay));
  const recent = history.data && origin ? history.data.daily.filter((d) => d.date <= origin) : undefined;
  const { hash } = useLocation();
  const ready = Boolean(forecast.data && history.data);

  // Links to "#forecast" land here once the panel has its content.
  useEffect(() => {
    if (hash === "#forecast" && ready) document.getElementById("forecast")?.scrollIntoView({ block: "start" });
  }, [hash, ready]);

  const notYet = !overview.data?.available || (forecast.error instanceof ApiError && forecast.error.status === 404);
  return (
    <Panel id="forecast" className="mb-5" title="Next 7 days (forecast)"
      aside={<Link to="/forecast" className="text-brand-ink hover:underline">All forecasts</Link>}>
      {overview.error ? <ErrorState error={overview.error} onRetry={overview.refetch} what="forecast" />
        : overview.isLoading ? <Loading rows={4} label="Loading the forecast" />
        : notYet ? <Empty title="No forecast for this merchant yet" />
        : forecast.error ? <ErrorState error={forecast.error} onRetry={forecast.refetch} what="forecast" />
        : !forecast.data || !origin ? <Loading rows={4} label="Loading the forecast" />
        : (() => {
          const f = forecast.data;
          return (
            <>
              {f.alert_message && (
                <div className="mb-3 space-y-2">
                  <div className="flex flex-wrap gap-1">{f.alerts.map((c) => <AlertChip key={c} code={c} />)}</div>
                  <Note tone={f.alerts.includes("inactive_at_origin") ? "caution" : "info"}>{f.alert_message}</Note>
                </div>
              )}
              <p className="num mb-2 text-[0.8125rem] text-ink-soft">
                Expected: <span className="font-semibold text-ink">{count(f.expected_transactions_7d)}</span> transactions
                {" "}and a value of {amount(f.expected_amount_7d)} from {day(f.days[0]?.date, false)} to {day(f.days[f.days.length - 1]?.date)},
                {" "}if no operational anomaly happens.
              </p>
              {history.error ? <ErrorState error={history.error} onRetry={history.refetch} what="recent activity" />
                : !recent ? <Loading rows={3} label="Loading recent activity" />
                : <ForecastChart origin={origin} height={200} data={forecastPoints(recent, f.days)}
                    label={`${merchantId} transactions: last ${HISTORY_DAYS} days and the 7-day forecast`} />}
              <div className="mt-3 overflow-x-auto">
                <table className="w-full min-w-[420px] text-left text-[0.8125rem]">
                  <thead className="border-b border-rule text-xs text-muted">
                    <tr>
                      <th scope="col" className="py-2 pr-3 font-medium">Day</th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">Expected</th>
                      <th scope="col" className="py-2 pr-3 text-right font-medium">80% range</th>
                      <th scope="col" className="py-2 text-right font-medium">95% range</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule-soft">
                    {f.days.map((d) => (
                      <tr key={d.date}>
                        <td className="num py-2 pr-3">{d.day_of_week.slice(0, 3)} {day(d.date, false)}{d.holiday ? ` · ${d.holiday}` : ""}</td>
                        <td className="num py-2 pr-3 text-right">{count(d.forecast_count)}</td>
                        <td className="num py-2 pr-3 text-right">{range(d.lower_80, d.upper_80)}</td>
                        <td className="num py-2 text-right text-muted">{range(d.lower_95, d.upper_95)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="mt-2 text-xs text-muted">
                Based on {count(f.normal_days)} normal days of {count(f.history_days)}. Ranges show where the day's count
                should fall 80% and 95% of the time.
              </p>
            </>
          );
        })()}
    </Panel>
  );
}
