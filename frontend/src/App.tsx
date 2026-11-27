import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router";
import { Shell } from "./components/Shell";
import { Empty, Loading } from "./components/ui";

// Each page is its own chunk, so the charting code loads only where it is used.
const Overview = lazy(() => import("./pages/Overview"));
const Incidents = lazy(() => import("./pages/Incidents"));
const IncidentDetail = lazy(() => import("./pages/IncidentDetail"));
const Anomalies = lazy(() => import("./pages/Anomalies"));
const AnomalyDetail = lazy(() => import("./pages/AnomalyDetail"));
const Merchants = lazy(() => import("./pages/Merchants"));
const MerchantDetail = lazy(() => import("./pages/MerchantDetail"));
const Forecast = lazy(() => import("./pages/Forecast"));
const Method = lazy(() => import("./pages/Method"));
const Notifications = lazy(() => import("./pages/Notifications"));

export default function App() {
  return (
    <Shell>
      <Suspense fallback={<Loading rows={6} label="Loading the page" />}>
        <Routes>
          <Route path="/" element={<Overview />} />
          <Route path="/incidents" element={<Incidents />} />
          <Route path="/incidents/:id" element={<IncidentDetail />} />
          <Route path="/anomalies" element={<Anomalies />} />
          <Route path="/anomalies/:merchantId/:date" element={<AnomalyDetail />} />
          <Route path="/merchants" element={<Merchants />} />
          <Route path="/merchants/:id" element={<MerchantDetail />} />
          <Route path="/forecast" element={<Forecast />} />
          <Route path="/method" element={<Method />} />
          <Route path="/notifications" element={<Notifications />} />
          <Route path="*" element={
            <Empty title="This page does not exist">
              <Link to="/" className="font-medium text-brand-ink underline">Go to the overview</Link>
            </Empty>
          } />
        </Routes>
      </Suspense>
    </Shell>
  );
}
