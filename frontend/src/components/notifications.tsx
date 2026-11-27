// Notification centre: the bell with its panel, and the row shared with the history page.
import { clsx } from "clsx";
import { Bell, Check, Circle } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { usePeriods } from "../api/hooks";
import { dayRange } from "../lib/format";
import { setRead, useNotifications } from "../lib/notificationState";
import type { OpsNotification, Severity } from "../lib/notifications";
import { ErrorState, Loading, StatusChip } from "./ui";

const SEVERITY_STYLE: Record<Severity, { bar: string; tag: string }> = {
  critical: { bar: "border-l-active", tag: "bg-active text-white" },
  high: { bar: "border-l-recovering", tag: "border border-recovering/40 bg-recovering-soft text-[#7a4108]" },
  medium: { bar: "border-l-ink-soft", tag: "border border-rule bg-ledger text-ink-soft" },
  low: { bar: "border-l-rule", tag: "border border-rule text-muted" },
};

export function SeverityTag({ value, informational = false }: { value: Severity | null; informational?: boolean }) {
  if (informational) return <span className="inline-flex rounded-sm border border-rule bg-white px-1.5 py-0.5 text-xs text-ink-soft">Informational</span>;
  if (!value) return <span className="inline-flex rounded-sm border border-dashed border-rule px-1.5 py-0.5 text-xs text-muted">No severity</span>;
  return <span className={clsx("inline-flex rounded-sm px-1.5 py-0.5 text-xs font-medium capitalize", SEVERITY_STYLE[value].tag)}>{value}</span>;
}

/** What these notifications cover: the evaluation period only, replayed from historical data. */
export function NotificationScope({ className, detailed = false }: { className?: string; detailed?: boolean }) {
  const { test, train } = usePeriods();
  return (
    <div data-testid="notification-scope" className={clsx("text-xs text-ink-soft", className)}>
      <p>
        <span className="mr-1.5 inline-flex rounded-sm bg-ink px-1.5 py-0.5 font-medium text-white">Evaluation period</span>
        <span className="num font-medium text-ink">{test ? dayRange(test.start_date, test.end_date) : "…"}</span>
        <span className="text-muted"> · historical data, not live alerts</span>
      </p>
      {detailed && (
        <p className="mt-1.5 text-muted">
          Each notification is replayed from an incident the detector found in this period; nothing here arrives in
          real time. Incidents from the history period{train ? ` (${dayRange(train.start_date, train.end_date)})` : ""} are
          not notified; see them in the <Link to="/incidents?split=train" className="font-medium text-brand-ink hover:underline">incident queue</Link>.
        </p>
      )}
    </div>
  );
}

export function NotificationRow({ n, isRead, onOpen, compact = false }: {
  n: OpsNotification; isRead: boolean; onOpen?: () => void; compact?: boolean;
}) {
  return (
    <li data-testid="notification" data-id={n.id} data-read={isRead ? "true" : "false"}
      className={clsx("border-l-[3px] px-4 py-3", n.severity && !n.informational ? SEVERITY_STYLE[n.severity].bar : "border-l-rule",
        isRead ? "bg-panel" : "bg-brand-soft/50")}>
      <div className="flex items-start gap-3">
        <span className="mt-1.5 w-2 shrink-0" aria-hidden>
          {!isRead && <Circle className="size-2 fill-brand text-brand" />}
        </span>
        <div className="min-w-0 flex-1">
          <Link to={n.href} onClick={() => { setRead([n.id], true); onOpen?.(); }}
            className={clsx("block text-[0.875rem] leading-snug text-ink hover:text-brand-ink hover:underline", !isRead && "font-semibold")}>
            {n.title}
          </Link>
          <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted">
            <SeverityTag value={n.severity} informational={n.informational} />
            <span className="num">{dayRange(n.startDate, n.endDate)}</span>
            {!compact && <span>· {n.incidentId}</span>}
            <StatusChip status={n.status} />
            {!isRead && <span className="sr-only">Unread.</span>}
          </div>
          {n.detail && !compact && <p className="mt-1.5 text-[0.8125rem] text-ink-soft">{n.detail}</p>}
        </div>
        <button type="button" onClick={() => setRead([n.id], !isRead)}
          aria-label={`${isRead ? "Mark as unread" : "Mark as read"}: ${n.title}`}
          className="shrink-0 rounded-sm p-1.5 text-muted hover:bg-ledger hover:text-ink">
          {isRead ? <Circle aria-hidden className="size-3.5" /> : <Check aria-hidden className="size-3.5" />}
        </button>
      </div>
    </li>
  );
}

const PANEL_ITEMS = 6;

export function NotificationBell({ tone }: { tone: "light" | "dark" }) {
  const [open, setOpen] = useState(false);
  const [view, setView] = useState<"unread" | "all">("unread");
  const box = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const location = useLocation();
  const { items, read, unread, isLoading, error, refetch } = useNotifications();

  useEffect(() => setOpen(false), [location.pathname]);
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    const onDown = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("mousedown", onDown); };
  }, [open]);

  const shown = (view === "unread" ? items.filter((n) => !read.has(n.id)) : items).slice(0, PANEL_ITEMS);
  const label = `Notifications, ${unread} unread`;

  return (
    <div ref={box} className="relative">
      <button type="button" onClick={() => { setView(unread ? "unread" : "all"); setOpen((o) => !o); }}
        aria-label={label} aria-expanded={open} aria-controls={panelId} aria-haspopup="dialog" data-testid="notification-bell"
        className={clsx("relative rounded-sm p-1.5", tone === "dark" ? "text-white hover:bg-white/10" : "text-ink-soft hover:bg-ledger hover:text-ink")}>
        <Bell aria-hidden className="size-5" />
        {unread > 0 && (
          <span aria-hidden data-testid="notification-count"
            className="num absolute -right-1 -top-1 min-w-[1.125rem] rounded-full bg-active px-1 text-center text-[0.6875rem] font-semibold leading-[1.125rem] text-white">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {open && (
        <div id={panelId} role="dialog" aria-label="Notifications"
          className="fixed inset-x-3 top-[3.75rem] z-40 overflow-hidden rounded-md border border-rule bg-panel text-ink shadow-[0_8px_24px_rgba(28,37,50,0.14)] sm:left-auto sm:w-[25rem] lg:absolute lg:inset-x-auto lg:right-0 lg:top-full lg:mt-2">
          <div className="flex items-center justify-between gap-3 border-b border-rule-soft px-4 py-3">
            <div>
              <h2 className="text-[0.9375rem] font-semibold">Notifications</h2>
              <p className="num text-xs text-muted">{unread} unread of {items.length}</p>
            </div>
            <button type="button" disabled={!unread} onClick={() => setRead(items.map((n) => n.id), true)}
              className="rounded-sm px-2 py-1 text-xs font-medium text-brand-ink hover:bg-brand-soft disabled:cursor-default disabled:text-faint disabled:hover:bg-transparent">
              Mark all as read
            </button>
          </div>
          <NotificationScope className="border-b border-rule-soft bg-ledger px-4 py-2" />
          <div role="tablist" aria-label="Show" className="flex gap-1 border-b border-rule-soft px-3 py-2">
            {(["unread", "all"] as const).map((v) => (
              <button key={v} type="button" role="tab" aria-selected={view === v} onClick={() => setView(v)}
                className={clsx("rounded-sm px-2.5 py-1 text-xs", view === v ? "bg-ink font-medium text-white" : "text-ink-soft hover:bg-ledger")}>
                {v === "unread" ? `Unread (${unread})` : `All (${items.length})`}
              </button>
            ))}
          </div>
          <div className="max-h-[min(60vh,28rem)] overflow-y-auto">
            {isLoading ? <div className="p-4"><Loading rows={3} label="Loading notifications" /></div>
              : error ? <div className="p-4"><ErrorState error={error} onRetry={refetch} what="notifications" /></div>
              : shown.length === 0 ? (
                <p className="px-4 py-8 text-center text-[0.8125rem] text-muted">
                  {view === "unread" && items.length ? "No unread notifications in the evaluation period." : "No notifications for the evaluation period."}
                </p>
              ) : (
                <ul className="divide-y divide-rule-soft">
                  {shown.map((n) => <NotificationRow key={n.id} n={n} isRead={read.has(n.id)} onOpen={() => setOpen(false)} compact />)}
                </ul>
              )}
          </div>
          <div className="border-t border-rule-soft px-4 py-2.5">
            <Link to="/notifications" className="text-[0.8125rem] font-medium text-brand-ink hover:underline">Open notification history</Link>
          </div>
        </div>
      )}
    </div>
  );
}
