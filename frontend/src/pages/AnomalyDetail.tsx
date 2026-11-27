import { ArrowLeft, ListChecks } from "lucide-react";
import { Link, useParams } from "react-router";
import { useAnomaly, useIncidents } from "../api/hooks";
import { CriticalityTag, ErrorState, Loading, Note, PageHeader, Panel, SharedTag, SplitTag, Stat, StatusChip } from "../components/ui";
import { day, decimal, indicatorLabel, indicatorValue, plainText, referenceLabel, signalLabel, signedPct, typeLabel } from "../lib/format";

// The explanation text may carry labelled parts ("Normal level:", "Suggested next step:",
// "Detection:"). They are split out for display only; the words are the API's own.
// Text without these labels is shown unchanged as "what happened".
const PARTS = [["normal", "Normal level:"], ["next", "Suggested next step:"], ["detection", "Detection:"]] as const;
type Parts = { what: string; normal?: string; next?: string; detection?: string };

export function splitExplanation(text: string): Parts {
  const found = PARTS.map(([key, label]) => ({ key, label, at: text.indexOf(` ${label} `) }))
    .filter((p) => p.at >= 0).sort((a, b) => a.at - b.at);
  const parts: Parts = { what: (found.length ? text.slice(0, found[0].at) : text).trim() };
  found.forEach((p, i) => {
    parts[p.key] = text.slice(p.at + p.label.length + 2, i + 1 < found.length ? found[i + 1].at : undefined).trim();
  });
  return parts;
}

function Explanation({ text }: { text: string }) {
  const p = splitExplanation(plainText(text));
  return (
    <div className="space-y-3">
      <p className="text-[0.9375rem] leading-relaxed text-ink">{p.what}</p>
      {p.next && (
        <div className="rounded-sm border-l-4 border-brand bg-ledger px-4 py-3" data-testid="next-step">
          <p className="flex items-center gap-1.5 text-[0.8125rem] font-semibold text-brand-ink">
            <ListChecks aria-hidden className="size-4" /> What to do next
          </p>
          <p className="mt-1 text-[0.9375rem] text-ink">{p.next}</p>
        </div>
      )}
      {p.normal && (
        <p className="text-[0.8125rem] text-muted"><span className="font-medium text-ink">How the usual level in this explanation is calculated: </span>{p.normal}</p>
      )}
      {p.detection && <p className="text-[0.8125rem] text-muted"><span className="font-medium text-ink">Detection: </span>{p.detection}</p>}
    </div>
  );
}

export default function AnomalyDetail() {
  const { merchantId = "", date = "" } = useParams();
  const anomaly = useAnomaly(merchantId, date);
  // The incident (if any) that contains this merchant-day.
  const incidents = useIncidents({ split: "all", merchant_id: merchantId, start_date: date, end_date: date, limit: 10 });

  return (
    <>
      <Link to="/anomalies" className="mb-3 inline-flex items-center gap-1 text-[0.8125rem] text-brand-ink hover:underline">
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
                  {a.explanation ? <Explanation text={a.explanation} />
                    : <p className="text-muted">No explanation: the model did not flag this day.</p>}
                  {a.contributing_factors && (
                    <p className="mt-3 text-[0.8125rem] text-muted"><span className="font-medium text-ink">Contributing factors: </span>{plainText(a.contributing_factors)}</p>
                  )}
                  <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-4">
                    <Stat label={indicatorLabel(a.indicator)} value={indicatorValue(a.indicator, a.observed_value)} sub="observed" />
                    <Stat label="Model reference" value={indicatorValue(a.indicator, a.reference_value)} sub={referenceLabel(a.reference_method)} />
                    <Stat label="Deviation" value={signedPct(a.deviation_pct, 0)} />
                    <Stat label="Model score" value={decimal(a.anomaly_score, 1)} sub="0–100, not a probability" />
                  </dl>
                </Panel>
                <div className="space-y-5">
                  <Panel title="Model classification">
                    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-[0.8125rem]">
                      <div><dt className="text-muted">Type</dt><dd className="mt-0.5 font-medium">{typeLabel(a.anomaly_type)}</dd></div>
                      <div><dt className="text-muted">Found by</dt><dd className="mt-0.5 font-medium">{signalLabel(a.signal)}</dd></div>
                      <div><dt className="text-muted">Criticality</dt><dd className="mt-1"><CriticalityTag value={a.criticality} /></dd></div>
                    </dl>
                    <p className="mt-3 text-xs text-muted">Criticality bands come from the score. They are provisional until SATIM agrees its own severity levels.</p>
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
                  <Link to={`/merchants/${a.merchant_id}`} className="inline-block text-[0.8125rem] font-medium text-brand-ink hover:underline">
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
