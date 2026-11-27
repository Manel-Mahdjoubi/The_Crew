// Full notification history with severity and read/unread filters (filters live in the URL).
import { Segmented, useUrlState } from "../components/controls";
import { NotificationRow, NotificationScope } from "../components/notifications";
import { Empty, ErrorState, Loading, Note, PageHeader, Panel } from "../components/ui";
import { setRead, useNotifications } from "../lib/notificationState";
import { SEVERITIES } from "../lib/notifications";

export default function Notifications() {
  const { get, set } = useUrlState();
  const status = get("status", "all");
  const severity = get("severity", "all");
  const { items, read, unread, isLoading, error, refetch } = useNotifications();

  // Only offer the severity levels the data actually contains, plus "Informational" when present.
  const matches = (n: (typeof items)[number], level: string) =>
    level === "informational" ? n.informational : !n.informational && n.severity === level;
  const levels = [...SEVERITIES, "informational"].filter((s) => items.some((n) => matches(n, s)));
  const bySeverity = items.filter((n) => severity === "all" || matches(n, severity));
  const shown = bySeverity.filter((n) => status === "all" || (status === "unread") === !read.has(n.id));
  const unreadShown = shown.filter((n) => !read.has(n.id));

  return (
    <>
      <PageHeader title="Notifications" lead="One notification per incident the detector found in the evaluation period: interruptions, high rejection rates, unusual volumes, possible shared incidents and, for information, atypical patterns." />
      <NotificationScope detailed className="mb-4 rounded-md border border-rule bg-panel px-4 py-3" />
      <Panel bodyClassName="p-0">
        <div className="flex flex-wrap items-end justify-between gap-3 border-b border-rule-soft p-3">
          <div className="flex min-w-0 max-w-full flex-wrap gap-3 [&>*]:max-w-full [&>*]:overflow-x-auto [&_button]:whitespace-nowrap">
            <Segmented label="Read status" value={status} onChange={(v) => set({ status: v === "all" ? undefined : v })}
              options={[{ value: "all", label: "All", count: items.length }, { value: "unread", label: "Unread", count: unread },
                { value: "read", label: "Read", count: items.length - unread }]} />
            {levels.length > 0 && (
              <Segmented label="Severity" value={severity} onChange={(v) => set({ severity: v === "all" ? undefined : v })}
                options={[{ value: "all", label: "All severities", count: items.length },
                  ...levels.map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1), count: items.filter((n) => matches(n, s)).length }))]} />
            )}
          </div>
          <div className="flex gap-2">
            <button type="button" disabled={!unreadShown.length} onClick={() => setRead(unreadShown.map((n) => n.id), true)}
              className="h-8 rounded-sm border border-rule bg-white px-3 text-[0.8125rem] text-ink hover:border-faint disabled:cursor-default disabled:text-faint">
              Mark shown as read
            </button>
          </div>
        </div>
        {isLoading ? <div className="p-4"><Loading rows={5} label="Loading notifications" /></div>
          : error ? <div className="p-4"><ErrorState error={error} onRetry={refetch} what="notifications" /></div>
          : items.length === 0 ? <div className="p-4"><Empty title="No notifications">The detector found no incident of these types in the evaluation period.</Empty></div>
          : shown.length === 0 ? (
            <div className="p-4">
              <Empty title={status === "unread" ? "No unread notifications" : status === "read" ? "No read notifications" : "No notifications match"}>
                {status === "unread" ? "Everything in this view has been read." : "Change the filters to see more."}
              </Empty>
            </div>
          ) : (
            <ul className="divide-y divide-rule-soft" aria-label="Notifications">
              {shown.map((n) => <NotificationRow key={n.id} n={n} isRead={read.has(n.id)} />)}
            </ul>
          )}
        <div className="border-t border-rule-soft px-4 py-3">
          <Note>
            Severity is the detector's criticality of the incident's strongest day (provisional bands, D-017); only
            the levels present in the data are offered. Atypical-pattern incidents are informational: the detector
            marks them lower confidence, so they carry no severity level. Status is the incident's status on the last
            data day; the data has no status history, so no status-change notifications are generated. Read status is
            saved in this browser only.
          </Note>
        </div>
      </Panel>
    </>
  );
}
