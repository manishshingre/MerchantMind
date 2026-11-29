type Period = { starts_after: string; ends_at: string };
type Metric = {
  value: number | null;
  previous_value: number | null;
  unit: "paise" | "basis_points" | "units";
  numerator: number | null;
  denominator: number | null;
  denominator_label: string;
  reason: string | null;
};
export type Scorecard = { period: Period; previous_period: Period; timezone: string; metrics: Record<string, Metric> };

const labels: Record<string, string> = {
  revenue_growth: "Revenue growth",
  average_order_value: "Average order value",
  repeat_customer_rate: "Repeat customer rate",
  campaign_profit: "Measured campaign contribution profit",
  redemption_rate: "Offer redemption rate",
  recorded_waste: "Recorded waste",
};

function valueLabel(value: number, unit: Metric["unit"]) {
  if (unit === "paise") return new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" }).format(value / 100);
  if (unit === "basis_points") return new Intl.NumberFormat("en-IN", { style: "percent", maximumFractionDigits: 2 }).format(value / 10000);
  return `${value.toLocaleString("en-IN")} units`;
}

export function GrowthScorecard({ scorecard }: { scorecard: Scorecard }) {
  const date = new Intl.DateTimeFormat("en-IN", {
    day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: scorecard.timezone,
  });
  const range = ({ starts_after, ends_at }: Period) => `${date.format(new Date(starts_after))} to ${date.format(new Date(ends_at))}`;
  return (
    <section className="mt-5 grid gap-4">
      <div className="text-sm text-slate-700">
        <p>{range(scorecard.period)} · Synthetic demo data</p>
        <details className="mt-1"><summary className="cursor-pointer">Comparison period</summary>{range(scorecard.previous_period)}</details>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        {Object.entries(labels).map(([key, label]) => {
          const metric = scorecard.metrics[key];
          return <article key={key} className="rounded-xl border border-emerald-950/10 bg-white p-4">
            <h2 className="font-medium">{label}</h2>
            <p className="mt-1 text-xl font-semibold">{metric.value === null ? "Unavailable" : valueLabel(metric.value, metric.unit)}</p>
            {metric.reason && <p className="mt-1 text-sm text-slate-700">{metric.reason}</p>}
            {metric.previous_value !== null && <p className="mt-1 text-sm text-slate-700">
              Previous period · {valueLabel(metric.previous_value, metric.unit)}
            </p>}
            {metric.denominator !== null && <details className="mt-1 text-sm text-slate-700"><summary className="cursor-pointer">Details</summary>
              {metric.denominator.toLocaleString("en-IN")} {metric.denominator_label}
            </details>}
          </article>;
        })}
      </div>
    </section>
  );
}
