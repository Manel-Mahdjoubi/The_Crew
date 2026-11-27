// Look ahead (extension E1): the network and merchant forecast for the next 7 days, its alerts,
// and how accurate it measured in the backtest. Every number comes from /api/forecast*.
import { Link } from "react-router";
import { useDashboard, useFilterOptions, useForecast, useForecastBacktest, useForecastMerchants } from "../api/hooks";
import type { BacktestRow, ForecastOverview } from "../api/types";
import { AlertChip } from "../components/AlertChip";
import { ForecastChart, forecastPoints } from "../components/ForecastChart";
import { DataPeriodBadge } from "../components/Shell";
import { Select, useUrlState } from "../components/controls";
import { Empty, ErrorState, Loading, Note, PageHeader, Panel, Stat } from "../components/ui";
import { addDays, amount, count, day, pct } from "../lib/format";
import { alertCodes, methodLabel, range } from "../lib/forecast";

const HISTORY_DAYS = 28;

export default function Forecast() {
  const forecast = useForecast();
  const origin = forecast.data?.origin ?? undefined;
  return (
    <>
      <PageHeader title="Look ahead: next 7 days"
        lead={origin
          ? <>Expected normal activity, from data through {day(origin)}: what to expect if no operational anomaly happens. A forecast, not a guarantee.</>
          : "Expected normal activity for the next 7 days."}>
        <DataPeriodBadge className="text-right" />
      </PageHeader>
      {forecast.error ? <ErrorState error={forecast.error} onRetry={forecast.refetch} what="forecast" />
        : forecast.isLoading ? <Loading rows={8} label="Loading the forecast" />
        : !forecast.data?.available || !origin
          ? <Empty title="No forecast yet">Run <code className="num">python backend/forecast/forecast.py</code> from the repository root.</Empty>
          : <ForecastBody data={forecast.data} origin={origin} />}
    </>
  );
}

function ForecastBody({ data, origin }: { data: ForecastOverview; origin: string }) {
  const history = useDashboard({ start_date: addDays(origin, -(HISTORY_DAYS - 1)), end_date: origin });
  const network = data.network;
  return (
    <>
      <Panel id="forecast-summary" className="mb-5" title={`Network, ${day(network[0]?.date, false)} – ${day(network[network.length - 1]?.date)}`}>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
          <Stat label="Expected transactions" value={count(data.expected_transactions_total)} sub={`over ${network.length} days`} />
          <Stat label="Expected value" value={amount(data.expected_amount_total)} sub="currency not stated" />
          <Stat label="Merchants to watch" value={count(data.merchants_with_alerts)} sub="with a forecast alert" />
          <Stat label="Method in use" value={<span className="text-[0.9375rem]">{methodLabel(data.method)}</span>} sub="chosen by the backtest" />
        </dl>
      </Panel>

      <Panel id="network-forecast" className="mb-5" title="Network transactions: last 28 days and the next 7"
        aside="Solid: actual · dashed: expected · bands: 80% and 95% ranges">
        {history.error ? <ErrorState error={history.error} onRetry={history.refetch} what="recent activity" />
          : !history.data ? <Loading rows={4} label="Loading recent activity" />
          : <ForecastChart origin={origin} data={forecastPoints(history.data.daily, network)}
              label={`Network transactions: last ${HISTORY_DAYS} days and the 7-day forecast`} />}
      </Panel>

      <Panel id="forecast-days" className="mb-5" title="Day by day" bodyClassName="p-0">
        <div className="overflow-x-auto">
          <table className="w-full min-w-[720px] text-left text-[0.8125rem]">
            <thead className="border-b border-rule text-xs text-muted">
              <tr>
                <th scope="col" className="px-4 py-2.5 font-medium">Day</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">Expected transactions</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">80% range</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">95% range</th>
                <th scope="col" className="py-2.5 pr-4 text-right font-medium">Expected value</th>
                <th scope="col" className="py-2.5 pr-4 font-medium">Notes</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule-soft">
              {network.map((d) => (
                <tr key={d.date}>
                  <td className="num px-4 py-2.5 font-medium">{d.day_of_week.slice(0, 3)} {day(d.date, false)}
                    {d.holiday && <span className="block text-xs font-normal text-muted">{d.holiday}</span>}</td>
                  <td className="num py-2.5 pr-4 text-right">{count(d.forecast_count)}</td>
                  <td className="num py-2.5 pr-4 text-right">{range(d.lower_80, d.upper_80)}</td>
                  <td className="num py-2.5 pr-4 text-right text-muted">{range(d.lower_95, d.upper_95)}</td>
                  <td className="num py-2.5 pr-4 text-right">{amount(d.forecast_amount)}</td>
                  <td className="py-2.5 pr-4">
                    <div className="flex flex-wrap gap-1">{alertCodes(d.alerts).map((c) => <AlertChip key={c} code={c} />)}</div>
                    {d.alert_message && <p className="mt-1 max-w-md text-xs text-muted">{d.alert_message}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>

      <div className="mb-5 grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <MerchantsToWatch />
        <Accuracy data={data} />
      </div>
      <AllMerchants />
    </>
  );
}

function MerchantsToWatch() {
  const result = useForecastMerchants({});
  const watch = (result.data?.items ?? []).filter((m) => m.alerts.length);
  return (
    <Panel id="watch" title="Merchants to watch" bodyClassName="p-0" aside="Forecast alerts">
      {result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="merchant forecasts" /></div>
        : !result.data ? <div className="p-4"><Loading rows={3} /></div>
        : watch.length === 0 ? <div className="p-4"><Empty title="No merchant has a forecast alert" /></div>
        : (
          <ul className="divide-y divide-rule-soft">
            {watch.map((m) => (
              <li key={m.merchant_id} className="px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <Link to={`/merchants/${m.merchant_id}#forecast`} className="num font-medium text-ink hover:text-brand-ink hover:underline">{m.merchant_id}</Link>
                  <span className="text-xs text-muted">{m.merchant_category}</span>
                  {m.alerts.map((c) => <AlertChip key={c} code={c} />)}
                </div>
                {m.alert_message && <p className="mt-1 text-[0.8125rem] text-ink-soft">{m.alert_message}</p>}
                <p className="num mt-1 text-xs text-muted">Expected: {count(m.expected_transactions_7d)} transactions over 7 days</p>
              </li>
            ))}
          </ul>
        )}
    </Panel>
  );
}

function Accuracy({ data }: { data: ForecastOverview }) {
  const result = useForecastBacktest({ subset: "normal", horizon: "all" });
  const model = data.model;
  const rows = (result.data?.items ?? []).filter((r) => r.scope === "merchant")
    .sort((a, b) => (a.wape ?? Infinity) - (b.wape ?? Infinity));
  const chosen = result.data?.chosen_method ?? data.method;
  const networkRow = result.data?.items.find((r) => r.scope === "network" && r.method === chosen);
  const ml = rows.find((r) => r.method === "gradient_boosting");
  const inUse = rows.find((r) => r.method === chosen);
  const origins = result.data?.backtest_origins ?? [];
  return (
    <Panel id="accuracy" title="How accurate is this?" aside="Backtest on normal days">
      {result.error ? <ErrorState error={result.error} onRetry={result.refetch} what="backtest results" />
        : !result.data ? <Loading rows={5} />
        : (
          <>
            <p className="mb-3 text-[0.8125rem] text-ink-soft">
              {origins.length === 2 && <>Each forecast made between {day(origins[0])} and {day(origins[1])} used only the days before it, and was compared with what happened. </>}
              Error = sum of absolute errors ÷ actual transactions (lower is better). Coverage = share of days inside the range.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[480px] text-left text-[0.8125rem]">
                <thead className="border-b border-rule text-xs text-muted">
                  <tr>
                    <th scope="col" className="py-2 pr-3 font-medium">Method</th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">Error</th>
                    <th scope="col" className="py-2 pr-3 text-right font-medium">80% coverage</th>
                    <th scope="col" className="py-2 text-right font-medium">95% coverage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-rule-soft">
                  {rows.map((r: BacktestRow) => (
                    <tr key={r.method} className={r.method === chosen ? "bg-ledger" : undefined}>
                      <td className="py-2 pr-3">{methodLabel(r.method)}
                        {r.method === chosen && <span className="ml-1.5 inline-block whitespace-nowrap rounded-sm bg-ink px-1 py-0.5 text-2xs font-medium text-white">In use</span>}</td>
                      <td className="num py-2 pr-3 text-right">{pct(r.wape)}</td>
                      <td className="num py-2 pr-3 text-right">{pct(r.coverage_80, 0)}</td>
                      <td className="num py-2 text-right">{pct(r.coverage_95, 0)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="mt-3 space-y-2">
              {networkRow && (
                <Note>Network-wide, the method in use misses by {pct(networkRow.wape)} on average; its 80% range contained
                  {" "}{pct(networkRow.coverage_80, 0)} of actual days and its 95% range {pct(networkRow.coverage_95, 0)}, so network ranges are slightly narrow.</Note>
              )}
              {ml && inUse && chosen !== "gradient_boosting" && (
                <Note>A machine-learning model (gradient boosting) was tested on the same days: error {pct(ml.wape)} against
                  {" "}{pct(inUse.wape)} for the method in use, so the simpler model is kept.</Note>
              )}
              {model?.detector_output_available && (
                <Note>{model.detector_flags_used
                  ? "Days flagged by the anomaly detector are kept out of the history the forecast learns from."
                  : "Days flagged by the anomaly detector were tested as extra exclusions. They did not make the forecast more accurate, so the forecast uses the training labels and its own filter for unusual days instead."}</Note>
              )}
              {model && (
                <Note tone="caution">The public-holiday effect is estimated from {count(model.holiday_days_seen)} past holiday
                  {model.holiday_days_seen === 1 ? "" : "s"} (activity at {pct(model.holiday_factor, 0)} of normal), so treat holiday forecasts with care.</Note>
              )}
            </div>
          </>
        )}
    </Panel>
  );
}

function AllMerchants() {
  const { get, set } = useUrlState();
  const category = get("category");
  const sortBy = get("sort", "expected_transactions_7d");
  const options = useFilterOptions();
  const result = useForecastMerchants({ category: category || undefined, sort_by: sortBy,
    order: sortBy === "merchant_id" ? "asc" : "desc" });
  return (
    <Panel id="forecast-merchants" title="All merchants, next 7 days" bodyClassName="p-0"
      aside={<span className="num">{result.data ? `${result.data.total} merchants` : ""}</span>}>
      <div className="flex flex-wrap items-end gap-3 border-b border-rule-soft px-4 py-3">
        <Select label="Category" value={category} onChange={(v) => set({ category: v || undefined })}
          options={[{ value: "", label: "All categories" }, ...(options.data?.categories ?? []).map((c) => ({ value: c, label: c }))]} />
        <Select label="Sort by" value={sortBy} onChange={(v) => set({ sort: v === "expected_transactions_7d" ? undefined : v })}
          options={[{ value: "expected_transactions_7d", label: "Expected transactions" },
            { value: "expected_amount_7d", label: "Expected value" }, { value: "merchant_id", label: "Merchant" }]} />
      </div>
      {result.error ? <div className="p-4"><ErrorState error={result.error} onRetry={result.refetch} what="merchant forecasts" /></div>
        : !result.data ? <div className="p-4"><Loading rows={6} /></div>
        : result.data.items.length === 0 ? <div className="p-4"><Empty title="No merchant in this category" /></div>
        : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-[0.8125rem]">
              <thead className="border-b border-rule text-xs text-muted">
                <tr>
                  <th scope="col" className="px-4 py-2.5 font-medium">Merchant</th>
                  <th scope="col" className="py-2.5 pr-4 text-right font-medium">Expected transactions</th>
                  <th scope="col" className="py-2.5 pr-4 text-right font-medium">Expected value</th>
                  <th scope="col" className="py-2.5 pr-4 font-medium">Alerts</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule-soft">
                {result.data.items.map((m) => (
                  <tr key={m.merchant_id} className="hover:bg-ledger/60">
                    <td className="px-4 py-2.5">
                      <Link to={`/merchants/${m.merchant_id}#forecast`} className="num font-medium text-ink hover:text-brand-ink hover:underline">{m.merchant_id}</Link>
                      <span className="block text-xs text-muted">{m.merchant_category}</span>
                    </td>
                    <td className="num py-2.5 pr-4 text-right">{count(m.expected_transactions_7d)}</td>
                    <td className="num py-2.5 pr-4 text-right">{amount(m.expected_amount_7d)}</td>
                    <td className="py-2.5 pr-4"><div className="flex flex-wrap gap-1">{m.alerts.map((c) => <AlertChip key={c} code={c} />)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
    </Panel>
  );
}
