import Link from "next/link";
import { api } from "../api-client";
import type { DemoMerchant } from "../business-profile/types";
import { HourlyChart } from "./hourly-chart";
import { ResearchPanel } from "./research-panel";
import type { Insights, Research } from "./types";

export const dynamic = "force-dynamic";

const number = new Intl.NumberFormat("en-IN");
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const panel = "min-w-0 rounded-xl border border-emerald-950/10 bg-white p-4 sm:p-6";
const segmentLabels = {
  recent_repeat: "Recent repeat buyers",
  recent_first_time: "Recent single-visit buyers",
  lapsed: "Lapsed buyers",
};

function hourLabel(hour: number) {
  return `${String(hour).padStart(2, "0")}:00`;
}

async function loadInsights(merchantId?: string) {
  const merchants = await api<DemoMerchant[]>("/demo/merchants");
  const merchant = merchants.find(({ id }) => id === merchantId) ?? merchants[0];
  if (!merchant) return { merchants };

  const path = `/merchants/${encodeURIComponent(merchant.id)}`;
  const [insights, research] = await Promise.all([
    api<Insights>(`${path}/insights`),
    api<Research>(`${path}/research`),
  ]);
  return { merchants, merchant, insights, research };
}

function MerchantInsights({ insights }: { insights: Insights }) {
  const formatDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: insights.timezone });
  const metrics = [
    ["Orders", number.format(insights.order_count)],
    ["Sales", rupees.format(insights.sales_paise / 100)],
    ["Average basket", insights.average_basket_paise === null ? "Unavailable" : rupees.format(insights.average_basket_paise / 100)],
    ["Identified buyers", number.format(insights.identified_customers)],
  ];

  return (
    <>
      <p className="text-sm text-slate-700">
        Synthetic demo transactions · {formatDate.format(new Date(insights.period_start))} to{" "}
        {formatDate.format(new Date(insights.as_of))} ({insights.timezone})
      </p>
      <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {metrics.map(([label, value]) => (
          <div className="min-w-0 rounded-xl border border-emerald-950/10 bg-white px-3 py-4 sm:px-5" key={label}>
            <dt className="text-sm text-slate-700">{label}</dt>
            <dd className="mt-1 break-words text-lg font-semibold tabular-nums sm:text-2xl">{value}</dd>
          </div>
        ))}
      </dl>
      <section className={panel} aria-labelledby="hourly-heading">
        <h2 id="hourly-heading" className="text-lg font-semibold">Orders by hour</h2>
        <p className="mt-1 text-sm text-slate-700">
          Orders per open hour, using your current operating hours.
          {insights.typical_orders_per_open_hour !== null && (
            <> The dashed line shows the typical rate of {insights.typical_orders_per_open_hour}.</>
          )}
        </p>
        {insights.hourly_baselines.length > 0 && (
          <HourlyChart rows={insights.hourly_baselines}
            typical={insights.typical_orders_per_open_hour}
            slowHours={insights.slow_slots.map(({ hour }) => hour)} />
        )}
        <h3 className="mt-2 text-sm font-semibold">Slow hours</h3>
        {insights.slow_slots.length ? (
          <ul className="mt-2 flex flex-wrap gap-2">
            {insights.slow_slots.map((row) => (
              <li key={row.hour} className="rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-950">
                <strong>{hourLabel(row.hour)}–{hourLabel(row.hour + 1)}</strong>{" "}
                · {row.orders_per_open_hour} per open hour · {row.order_count} orders across {row.open_hours} open hours
              </li>
            ))}
          </ul>
        ) : (
          <p className="mt-2 text-sm text-slate-700">No hours met the slow-hour threshold in this period.</p>
        )}
      </section>
      <div className="grid gap-4 md:grid-cols-2">
        <section className={panel} aria-labelledby="pairs-heading">
          <h2 id="pairs-heading" className="text-lg font-semibold">Often bought together</h2>
          {insights.item_affinities.length ? (
            <ul className="mt-2 divide-y divide-emerald-950/10">
              {insights.item_affinities.map((pair) => (
                <li key={pair.item_ids.join(":")} className="py-2.5">
                  <p className="font-medium">{pair.item_names.join(" + ")}</p>
                  <p className="text-sm text-slate-700">
                    {number.format(pair.together_orders)} orders together · {pair.lift}× the expected pairing rate
                  </p>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-2 text-sm text-slate-700">No pairing had enough evidence in this period.</p>
          )}
        </section>
        <section className={panel} aria-labelledby="segments-heading">
          <h2 id="segments-heading" className="text-lg font-semibold">Customer segments</h2>
          <p className="mt-1 text-sm text-slate-700">Recent buyers visited in the last 28 days. Visit counts use the full eight weeks.</p>
          <ul className="mt-2 divide-y divide-emerald-950/10">
            {insights.customer_segments.map((segment) => (
              <li className="flex flex-wrap items-center justify-between gap-1 py-2.5 text-sm" key={segment.segment}>
                <span className="font-medium">{segmentLabels[segment.segment]}</span>
                <span className="tabular-nums text-slate-700">{segment.customer_count} buyers · {segment.opted_in_count} opted in</span>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </>
  );
}

export default async function GrowthInsightsPage({ searchParams }: {
  searchParams: Promise<{ merchant?: string }>;
}) {
  const { merchant } = await searchParams;
  const data = await loadInsights(merchant).catch((error: Error) => ({ error: error.message }));
  const selected = "merchant" in data ? data.merchant : undefined;
  return (
    <>
      <header className="border-b border-emerald-950/10 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between gap-2 px-5 py-5 sm:px-8">
          <Link href="/" className="text-lg font-bold tracking-tight">MerchantMind</Link>
          <nav aria-label="Dashboard" className="flex flex-wrap justify-end gap-3 text-sm font-medium text-emerald-800">
            <Link href={selected ? `/today?merchant=${encodeURIComponent(selected.id)}` : "/today"}>Today</Link>
            <Link href={selected ? `/business-profile?merchant=${encodeURIComponent(selected.id)}` : "/business-profile"}>
              Business profile
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Growth insights</h1>
        {"error" in data ? (
          <p role="alert" className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-950">{data.error}</p>
        ) : (
          <>
            <nav aria-label="Demo merchants" className="mt-5 flex flex-wrap gap-2">
              {data.merchants.map(({ id, name }) => (
                <Link key={id} href={`?merchant=${encodeURIComponent(id)}`}
                  aria-current={id === data.merchant?.id ? "page" : undefined}
                  className="rounded-lg border border-emerald-900/20 bg-white px-3 py-2 text-sm font-medium aria-[current=page]:bg-emerald-900 aria-[current=page]:text-white">
                  {name}
                </Link>
              ))}
            </nav>
            {data.merchant && data.insights && data.research ? (
              <div className="mt-5 grid gap-4">
                <MerchantInsights insights={data.insights} />
                <ResearchPanel key={data.merchant.id} merchantId={data.merchant.id} initial={data.research} />
              </div>
            ) : (
              <p className="mt-5">Seed the local demo to see growth insights.</p>
            )}
          </>
        )}
      </main>
    </>
  );
}
