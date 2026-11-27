// Watches the backend's /api/health. While it is unreachable, a banner says so and it is re-checked
// every few seconds; as soon as it answers again, every request that failed is run again.
import { useQuery, useQueryClient, type QueryClient } from "@tanstack/react-query";
import { WifiOff } from "lucide-react";
import { useEffect, useRef } from "react";
import { API_BASE_URL, api, START_BACKEND } from "../api/client";

/** Re-run every query currently in an error state (used after the API becomes reachable again). */
export const refetchFailed = (client: QueryClient) =>
  client.refetchQueries({ predicate: (q) => q.state.status === "error" });

export function ApiStatus() {
  const client = useQueryClient();
  const health = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    retry: false,
    refetchInterval: (q) => (q.state.status === "error" ? 4_000 : 60_000),
    refetchIntervalInBackground: false,
  });
  const wasDown = useRef(false);
  useEffect(() => {
    if (health.isError) wasDown.current = true;
    if (health.isSuccess && wasDown.current) {
      wasDown.current = false;
      void refetchFailed(client);
    }
  }, [health.isError, health.isSuccess, client]);

  if (!health.isError) return null;
  return (
    <div role="status" aria-live="polite" data-testid="api-status"
      className="mb-5 flex items-start gap-2.5 rounded-md border border-active/30 bg-active-soft px-3.5 py-2.5 text-[0.8125rem] text-active">
      <WifiOff aria-hidden className="mt-0.5 size-4 shrink-0" />
      <div>
        <p className="font-semibold">The API at {API_BASE_URL} is not reachable. Checking again every few seconds.</p>
        <p className="mt-0.5 text-[#7d1d14]">{START_BACKEND}. The pages reload by themselves when it answers.</p>
      </div>
    </div>
  );
}
