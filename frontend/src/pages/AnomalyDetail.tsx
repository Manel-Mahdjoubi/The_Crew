import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router";
import { useAnomaly, useIncidents } from "../api/hooks";
import { CriticalityTag, ErrorState, Loading, Note, PageHeader, Panel, SharedTag, SplitTag, Stat, StatusChip } from "../components/ui";
import { day, decimal, indicatorLabel, indicatorValue, signalLabel, signedPct, typeLabel } from "../lib/format";

export default function AnomalyDetail() {
  const { merchantId = "", date = "" } = useParams();
  const anomaly = useAnomaly(merchantId, date);
  // The incident (if any) that contains this merchant-day.
  const incidents = useIncidents({ split: "all", merchant_id: merchantId, start_date: date, end_date: date, limit: 10 });

  return (
    <>
      <Link to="/anomalies" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] text-teal hover:underline">
        <ArrowLeft aria-hidden className="size-4" /> Anomaly explorer
      </Link>
      {anomaly.isLoading ? <Loading rows={6} />
        : anomaly.error ? <ErrorState error={anomaly.error} onRetry={anomaly.refetch} what="anomaly" />
        : anomaly.data ? (() => {
          const a = anomaly.data;
          return (
            <>
              <PageHeader title={<span className="num">{a.merchant_id} on {day(a.date)}</span>}
                lead={<span className="flex flex-wrap items-center gap-2">
                  <span>{a.merchant_category}</span><SplitTag split={a.split} />
                  <span>{a.is_anomaly ? "Flagged by the model" : "Scored, not flagged"}</span>
                </span>} />
              <div className="grid gap-5 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
                <Panel title="Explanation">
                  {a.explanation ? <p className="text-[0.9375rem] leading-relaxed text-ink">{a.explanation}</p>
                    : <p className="text-muted">No explanation: the model did not flag this day.</p>}
                  {a.contributing_factors && (
                    <p className="mt-3 text-[0.8125rem] text-muted"><span className="font-medium text-ink">Contributing factors: </span>{a.contributing_factors}</p>
                  )}
                  <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
                    <Stat label={indicatorLabel(a.indicator)} value={indicatorValue(a.indicator, a.observed_value)} sub="observed" />
                    <Stat label="Reference" value={indicatorValue(a.indicator, a.reference_value)} sub={a.reference_method ?? "n/a"} />
                    <Stat label="Deviation" value={signedPct(a.deviation_pct, 0)} />
                    <Stat label="Model score" value={decimal(a.anomaly_score, 1)} sub="0–100, not a probability" />
                  </dl>
                </Panel>
                <div className="space-y-5">
                  <Panel title="Model classification">
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[0.8125rem]">
                      <div><dt className="text-muted">Type</dt><dd className="mt-0.5 font-medium">{typeLabel(a.anomaly_type)}</dd></div>
                      <div><dt className="text-muted">Signal</dt><dd className="mt-0.5 font-medium">{signalLabel(a.signal)}</dd></div>
                      <div><dt className="text-muted">Criticality</dt><dd className="mt-1"><CriticalityTag value={a.criticality} /></dd></div>
                    </dl>
                    <p className="mt-3 text-xs text-muted">Criticality bands come from the score and are provisional until the business taxonomy (B1) is written.</p>
                  </Panel>
                  <Panel title="Incident">
                    {incidents.isLoading ? <Loading rows={2} />
                      : incidents.error ? <ErrorState error={incidents.error} what="incident data" />
                      : incidents.data?.items.length ? incidents.data.items.map((i) => (
                        <Link key={i.incident_id} to={`/incidents/${i.incident_id}`} className="block rounded-sm border border-rule px-3 py-2 hover:bg-ledger">
                          <span className="flex flex-wrap items-center gap-2">
                            <span className="font-medium">{typeLabel(i.incident_type)}</span>
                            <StatusChip status={i.status} />{i.scope === "shared" && <SharedTag />}
                          </span>
                          <span className="num text-xs text-muted">{i.incident_id} · rank {i.priority_rank} · priority {decimal(i.priority_score, 1)}</span>
                        </Link>
                      )) : <p className="text-[0.8125rem] text-muted">This merchant-day is not part of any incident.</p>}
                  </Panel>
                  <Link to={`/merchants/${a.merchant_id}`} className="inline-block text-[0.8125rem] font-medium text-teal hover:underline">
                    Open {a.merchant_id}
                  </Link>
                </div>
              </div>
              {a.split === "train" && <div className="mt-5"><Note>History day: the detector was fit on the training period, so this score is not a clean holdout.</Note></div>}
            </>
          );
        })() : null}
    </>
  );
}
