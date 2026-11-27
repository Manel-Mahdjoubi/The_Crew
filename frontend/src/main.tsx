import { QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router";
import App from "./App";
import { ApiError, isConnectionError } from "./api/client";
import "./index.css";

const queryClient: QueryClient = new QueryClient({
  // A request that cannot reach the API re-checks /api/health at once, so the outage banner
  // appears immediately instead of at the next scheduled health check.
  queryCache: new QueryCache({
    onError: (error, query) => {
      if (isConnectionError(error) && query.queryKey[0] !== "health") {
        void queryClient.refetchQueries({ queryKey: ["health"] });
      }
    },
  }),
  defaultOptions: {
    queries: {
      staleTime: 5 * 60_000, // the data is historical: it only changes when the pipeline is rerun
      refetchOnWindowFocus: false,
      // Do not retry client errors (bad filter, unknown id) or server-side data problems.
      retry: (failures, error) => !(error instanceof ApiError && error.status >= 400) && failures < 2,
    },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
