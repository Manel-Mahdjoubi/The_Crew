// Recent actual activity followed by the 7-day forecast and its 80% / 95% ranges (Recharts).
import {
  Area, CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import type { ForecastBand } from "../api/types";
import { count, day } from "../lib/format";

export interface ForecastPoint {
  date: string;
  actual?: number | null;
  expected?: number | null;
  band80?: [number, number] | null;
  band95?: [number, number] | null;
}

/** History (actual counts) then forecast days, on one date axis. */
export function forecastPoints(history: { date: string; transaction_count: number }[], days: ForecastBand[]): ForecastPoint[] {
  return [
    ...history.map((d) => ({ date: d.date, actual: d.transaction_count })),
    ...days.map((d) => ({
      date: d.date,
      expected: d.forecast_count,
      band80: [d.lower_80, d.upper_80] as [number, number],
      band95: [d.lower_95, d.upper_95] as [number, number],
    })),
  ];
}

const LABELS: Record<string, string> = {
  actual: "Actual",
  expected: "Expected",
  band80: "80% range",
  band95: "95% range",
};

function show(value: unknown): string {
  if (Array.isArray(value)) return `${count(Number(value[0]))}–${count(Number(value[1]))}`;
  return typeof value === "number" ? count(value) : "n/a";
}

export function ForecastChart({ data, origin, label, height = 240 }: {
  data: ForecastPoint[];
  origin: string;
  label: string;
  height?: number;
}) {
  if (!data.length) return null;
  return (
    <div role="img" aria-label={label} style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--color-rule-soft)" vertical={false} />
          <XAxis dataKey="date" tickFormatter={(d: string) => day(d, false)} tick={{ fontSize: 11, fill: "var(--color-muted)" }}
            tickLine={false} axisLine={{ stroke: "var(--color-rule)" }} minTickGap={24} />
          <YAxis tickFormatter={(v: number) => count(v)} tick={{ fontSize: 11, fill: "var(--color-muted)" }}
            tickLine={false} axisLine={false} width={48} />
          <ReferenceLine x={origin} stroke="var(--color-faint)" strokeDasharray="2 3"
            label={{ value: "Last data day", position: "insideTopLeft", fontSize: 11, fill: "var(--color-muted)" }} />
          <Tooltip
            labelFormatter={(d) => day(String(d))}
            formatter={(value, name) => [show(value), LABELS[String(name)] ?? String(name)]}
            contentStyle={{ fontSize: 12, borderRadius: 2, borderColor: "var(--color-rule)" }}
          />
          <Area type="linear" dataKey="band95" name="band95" stroke="none" fill="var(--color-reference)" fillOpacity={0.1}
            isAnimationActive={false} connectNulls={false} />
          <Area type="linear" dataKey="band80" name="band80" stroke="none" fill="var(--color-reference)" fillOpacity={0.2}
            isAnimationActive={false} connectNulls={false} />
          <Line type="linear" dataKey="actual" name="actual" stroke="var(--color-ink)" strokeWidth={2}
            dot={{ r: 2, fill: "var(--color-ink)" }} isAnimationActive={false} connectNulls={false} />
          <Line type="linear" dataKey="expected" name="expected" stroke="var(--color-reference)" strokeWidth={2}
            strokeDasharray="5 3" dot={{ r: 2.5, fill: "var(--color-reference)" }} isAnimationActive={false} connectNulls={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
