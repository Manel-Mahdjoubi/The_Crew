import { clsx } from "clsx";
import { Activity, BookOpen, Menu, Radar, Store, TrendingUp, TriangleAlert, X } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router";
import { usePeriods } from "../api/hooks";
import { day } from "../lib/format";
import { ApiStatus } from "./ApiStatus";
import { NotificationBell } from "./notifications";

const NAV = [
  { to: "/", label: "Overview", icon: Activity, end: true },
  { to: "/incidents", label: "Incidents", icon: TriangleAlert, end: false },
  { to: "/anomalies", label: "Anomalies", icon: Radar, end: false },
  { to: "/merchants", label: "Merchants", icon: Store, end: false },
  { to: "/forecast", label: "Look ahead", icon: TrendingUp, end: false },
  { to: "/method", label: "How it works", icon: BookOpen, end: false },
];

/** "Data through 13 Nov 2026 · Daily aggregates", from the API's own date range. */
export function DataPeriodBadge({ className }: { className?: string }) {
  const { lastDay } = usePeriods();
  return (
    <p className={clsx("num text-xs text-muted", className)} data-testid="data-period">
      {lastDay ? `Data through ${day(lastDay)} · Daily aggregates` : "Daily aggregates"}
    </p>
  );
}

function NavList({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <ul className="space-y-0.5">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <li key={to}>
          <NavLink to={to} end={end} onClick={onNavigate}
            className={({ isActive }) => clsx(
              "flex items-center gap-2.5 rounded-sm px-2.5 py-2 text-[0.875rem] transition-colors",
              isActive ? "bg-white/10 font-medium text-white" : "text-[#b7c0cd] hover:bg-white/5 hover:text-white")}>
            {({ isActive }) => (
              <>
                <Icon aria-hidden className={clsx("size-4", isActive ? "text-[#7fd1cc]" : "text-[#8793a3]")} />
                {label}
              </>
            )}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

function Brand() {
  return (
    <div className="leading-tight">
      <p className="text-[0.9375rem] font-semibold tracking-[0.01em] text-white">SATIM</p>
      <p className="text-xs text-[#9aa5b4]">Payment operations desk</p>
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);
  const { lastDay } = usePeriods();

  return (
    <div className="min-h-screen lg:pl-56">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-sm focus:bg-white focus:px-3 focus:py-2">
        Skip to content
      </a>

      {/* Desktop: fixed left navigation */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-56 flex-col bg-ink px-3 py-5 lg:flex" aria-label="Main navigation">
        <div className="px-2.5"><Brand /></div>
        <nav className="mt-7 flex-1"><NavList /></nav>
        <div className="border-t border-white/10 px-2.5 pt-4 text-xs leading-relaxed text-[#9aa5b4]">
          <p>{lastDay ? `Data through ${day(lastDay)}` : "Historical data"}</p>
          <p>Daily aggregates, not live</p>
        </div>
      </aside>

      {/* Tablet and mobile: top bar and a slide-over menu */}
      <header className="sticky top-0 z-30 flex items-center justify-between bg-ink px-4 py-3 lg:hidden">
        <Brand />
        <div className="flex items-center gap-1.5">
          <NotificationBell tone="dark" />
          <button type="button" onClick={() => setOpen(true)} aria-expanded={open} aria-controls="mobile-nav"
            className="rounded-sm p-1.5 text-white hover:bg-white/10">
            <Menu aria-hidden className="size-5" /><span className="sr-only">Open navigation</span>
          </button>
        </div>
      </header>

      {/* Desktop: slim top bar with the notification bell */}
      <div className="sticky top-0 z-20 hidden items-center justify-end gap-3 border-b border-rule bg-ledger px-8 py-2 lg:flex">
        <span className="text-xs text-muted">Notifications: evaluation period, historical data, not live</span>
        <NotificationBell tone="light" />
      </div>
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button type="button" className="absolute inset-0 bg-ink/40" aria-label="Close navigation" onClick={() => setOpen(false)} />
          <nav id="mobile-nav" className="absolute inset-y-0 left-0 w-64 bg-ink px-3 py-5">
            <div className="mb-6 flex items-center justify-between px-2.5">
              <Brand />
              <button type="button" onClick={() => setOpen(false)} className="rounded-sm p-1.5 text-white hover:bg-white/10">
                <X aria-hidden className="size-5" /><span className="sr-only">Close navigation</span>
              </button>
            </div>
            <NavList onNavigate={() => setOpen(false)} />
          </nav>
        </div>
      )}

      <main id="main" className="mx-auto max-w-[1360px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8">
        <ApiStatus />
        {children}
      </main>
    </div>
  );
}
