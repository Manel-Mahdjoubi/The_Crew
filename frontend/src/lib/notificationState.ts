// Read/unread state of operator notifications, plus the hook that builds the notifications.
//
// Persistence: the IDs of read notifications are kept in this browser's localStorage. The API is
// read-only by design (D-018), so there is no server-side state: read status is per browser and
// profile, is not shared between operators or devices, and is lost if the browser data is cleared.
// Notification IDs come from the incident's content (see notifications.ts), so read status
// survives a pipeline rerun unless the incident itself changes.
import { useMemo, useSyncExternalStore } from "react";
import { useAnomalies, useIncidents } from "../api/hooks";
import { buildNotifications } from "./notifications";

export const READ_KEY = "satim.notifications.read.v1";

function load(): ReadonlySet<string> {
  try {
    const value: unknown = JSON.parse(window.localStorage.getItem(READ_KEY) ?? "[]");
    return new Set(Array.isArray(value) ? value.filter((v): v is string => typeof v === "string") : []);
  } catch {
    return new Set();
  }
}

let readIds = load();
const listeners = new Set<() => void>();
const emit = () => listeners.forEach((l) => l());

function save(next: Set<string>) {
  readIds = next;
  try {
    window.localStorage.setItem(READ_KEY, JSON.stringify([...next].sort()));
  } catch {
    // Storage unavailable (private mode, quota): keep the state for this session only.
  }
  emit();
}

// Another tab changed the read state.
window.addEventListener("storage", (e) => {
  if (e.key === READ_KEY) { readIds = load(); emit(); }
});

const subscribe = (l: () => void) => { listeners.add(l); return () => { listeners.delete(l); }; };

export const useReadIds = () => useSyncExternalStore(subscribe, () => readIds);

export function setRead(ids: string[], read: boolean) {
  const next = new Set(readIds);
  for (const id of ids) {
    if (read) next.add(id); else next.delete(id);
  }
  save(next);
}

/** Notifications for the evaluation (test) period, with their read state. */
export function useNotifications() {
  const incidents = useIncidents({ split: "test", limit: 1000 });
  const anomalies = useAnomalies({ split: "test", is_anomaly: "1", limit: 1000 });
  const read = useReadIds();
  const items = useMemo(
    () => (incidents.data && anomalies.data ? buildNotifications(incidents.data.items, anomalies.data.items) : []),
    [incidents.data, anomalies.data]);
  const unread = items.filter((n) => !read.has(n.id)).length;
  return {
    items, read, unread,
    isLoading: incidents.isLoading || anomalies.isLoading,
    error: incidents.error ?? anomalies.error,
    refetch: () => { void incidents.refetch(); void anomalies.refetch(); },
  };
}
