// A daily series against its reference, with an optional highlighted date range (Recharts).
import {
  CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { day } from "../lib/format";

export interface TrendPoint {
  date: string;
  value: number | null;
  reference?: number | null;
}

export function TrendChart({ data, valueLabel, referenceLabel, format, highlight, flatReference, flatReferenceLabel, height = 220 }: {
  data: TrendPoint[];
  valueLabel: string;
  referenceLabel?: string;
  format: (v: number | null) => string;
  highlight?: { start: string; end: string };
  flatReference?: number | null;
  flatReferenceLabel?: string;
  height?: number;
}) {
  if (!data.length) return null;
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
          <CartesianGrid stroke="var(--color-rule-soft)" vertical={false} />
          <XAxis dataKey="date" tickFormatter={(d: string) => day(d, false)} tick={{ fontSize: 11, fill: "var(--color-muted)" }}
            tickLine={false} axisLine={{ stroke: "var(--color-rule)" }} minTickGap={24} />
          <YAxis tickFormatter={(v: number) => format(v)} tick={{ fontSize: 11, fill: "var(--color-muted)" }}
            tickLine={false} axisLine={false} width={56} />
          {highlight && (
            <ReferenceArea x1={highlight.start} x2={highlight.end} fill="var(--color-active)" fillOpacity={0.07}
              stroke="var(--color-active)" strokeOpacity={0.25} ifOverflow="extendDomain" />
          )}
          {flatReference !== undefined && flatReference !== null && (
            <ReferenceLine y={flatReference} stroke="var(--color-reference)" strokeDasharray="4 3"
              label={{ value: flatReferenceLabel, position: "insideTopRight", fontSize: 11, fill: "var(--color-reference)" }} />
          )}
          <Tooltip
            labelFormatter={(d) => day(String(d))}
            formatter={(v, name) => [format(typeof v === "number" ? v : null), String(name)]}
            contentStyle={{ fontSize: 12, borderRadius: 2, borderColor: "var(--color-rule)" }}
          />
          <Line type="linear" dataKey="value" name={valueLabel} stroke="var(--color-ink)" strokeWidth={2}
            dot={{ r: 2.5, fill: "var(--color-ink)" }} isAnimationActive={false} connectNulls={false} />
          {referenceLabel && (
            <Line type="linear" dataKey="reference" name={referenceLabel} stroke="var(--color-reference)" strokeWidth={1.75}
              dot={false} isAnimationActive={false} connectNulls={false} />
          )}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
