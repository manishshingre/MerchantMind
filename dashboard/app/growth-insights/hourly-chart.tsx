"use client";

import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { HourlyBaseline } from "./types";

export function HourlyChart({ rows, slowHours, typical }: {
  rows: HourlyBaseline[]; slowHours: number[]; typical: number | null;
}) {
  const data = rows.map((row) => ({
    ...row,
    label: `${String(row.hour).padStart(2, "0")}:00`,
  }));
  return (
    <div className="h-60 min-w-0" aria-label="Hourly orders per open hour">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 12, right: 12, left: 0, bottom: 4 }}>
          <CartesianGrid stroke="#dbe5df" vertical={false} />
          <XAxis dataKey="label" tick={{ fontSize: 11 }} minTickGap={15} />
          <YAxis width={24} allowDecimals={false} tick={{ fontSize: 11 }} />
          <Tooltip />
          {typical !== null && <ReferenceLine y={typical} stroke="#52665b" strokeDasharray="4 4" />}
          <Bar name="Orders per open hour" dataKey="orders_per_open_hour" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {data.map((row) => <Cell key={row.hour} fill={slowHours.includes(row.hour) ? "#b45309" : "#0f766e"} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
