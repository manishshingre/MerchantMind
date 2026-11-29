"use client";

import { CopyPreview } from "./copy-preview";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import type { Profile } from "../business-profile/types";
import { getDemandForecast, getForecastBacktest, runAction } from "./actions";
import { Partner } from "./agent-partner";
import type { Audit, Campaign, Forecast, Inbox, Merchant, Recommendation, SwitchbackSlot, Tab } from "./types";

const panel = "min-w-0 rounded-xl border border-emerald-950/10 bg-white p-4 sm:p-6";
const primary = "rounded-md bg-emerald-900 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-60";
const secondary = "rounded-md border border-emerald-950/25 px-3 py-2 text-sm font-medium hover:bg-emerald-50 disabled:opacity-60";
const field = "block w-full rounded-md border border-emerald-950/25 bg-white px-2 py-1.5";
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const date = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Kolkata" });
const time = new Intl.DateTimeFormat("en-IN", { timeStyle: "short", timeZone: "Asia/Kolkata" });

function rupees(value: number | null) {
  return value === null ? "Unavailable" : money.format(value / 100);
}

function localDate(value: string) {
  return date.format(new Date(value));
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="min-w-0">
      <dt className="text-sm text-slate-700">{label}</dt>
      <dd className="mt-1 break-words font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

function ForecastSummary({ forecast }: { forecast: Forecast }) {
  return (
    <div className="mt-3 rounded-lg bg-emerald-50 px-3 py-3">
      <h3 className="text-sm font-semibold">Model forecast</h3>
      <dl className="mt-2 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Expected incremental profit" value={rupees(forecast.incremental_profit_paise)} />
        <Stat label="Expected incremental revenue" value={rupees(forecast.incremental_revenue_paise)} />
        <Stat label="P10–P90 contribution profit" value={`${rupees(forecast.p10_profit_paise)} to ${rupees(forecast.p90_profit_paise)}`} />
        <Stat label="Probability of positive profit" value={`${Math.round(forecast.positive_profit_probability * 100)}%`} />
        <Stat label="Maximum discount spend" value={rupees(forecast.maximum_cost_paise)} />
      </dl>
    </div>
  );
}

function AuditTrail({ entries }: { entries: Audit[] }) {
  if (!entries.length) return null;
  return (
    <details className="mt-3 rounded-lg border border-emerald-950/10 p-3 text-sm">
      <summary className="cursor-pointer font-medium">Audit trail</summary>
      <ul className="mt-2 space-y-2">
        {entries.map((entry, index) => (
          <li key={`${entry.event}:${index}`}>
            <span className="capitalize">{entry.event.replaceAll("_", " ")}</span> · {localDate(entry.occurred_at)}
            <dl className="break-all pl-3 text-slate-700">
              {Object.entries(entry.detail).map(([name, value]) => (
                <div className="flex flex-wrap gap-1" key={name}>
                  <dt>{name.replaceAll("_", " ")}</dt>
                  <dd>{String(value)}</dd>
                </div>
              ))}
            </dl>
          </li>
        ))}
      </ul>
    </details>
  );
}

function SlotSchedule({ slots }: { slots: SwitchbackSlot[] }) {
  if (!slots.length) return null;
  return <details className="mt-3 rounded-lg border border-emerald-950/10 p-3 text-sm">
    <summary className="cursor-pointer font-medium">Time-slot switchback schedule</summary>
    <ul className="mt-2 grid gap-1">
      {slots.map((slot) => <li key={slot.starts_at}>
        Pair {slot.pair} · {slot.arm === "treatment" ? "Treatment offer" : "Control"} · {localDate(slot.starts_at)} to {localDate(slot.ends_at)} IST
      </li>)}
    </ul>
  </details>;
}

type Action = Parameters<typeof runAction>[1];
type Decision = Extract<Action, { kind: "decision" }>;
type Run = (action: Action, success: string) => Promise<void>;

function OfferCard({ merchantId, item, run, busy }: { merchantId: string; item: Recommendation; run: Run; busy: boolean }) {
  const { candidate, forecast } = item;
  const [scenario, setScenario] = useState("profitable");
  const keys = useRef(new Map<string, string>());
  const unitCost = candidate.items.reduce((total, row) => total + row.cost_paise, 0);
  const price = candidate.items.reduce((total, row) => total + row.price_paise, 0);
  const offerPrice = price - Math.floor((price * candidate.discount_bps + 5000) / 10000);

  async function decide(decision: Decision["decision"], changes: Partial<Decision> = {}) {
    const signature = JSON.stringify([item.version, decision, changes]);
    const key = keys.current.get(signature) ?? crypto.randomUUID();
    keys.current.set(signature, key);
    await run({ kind: "decision", id: item.id, version: item.version, key, decision, ...changes },
      {
        approve: candidate.switchback_slots?.length ? "Campaign scheduled with matched treatment and control slots."
          : "Campaign scheduled with treatment and holdout assignments.",
        edit: "New version saved. Review it before approval.", reject: "Recommendation rejected.",
      }[decision]);
  }

  function edit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    void decide("edit", {
      discount: Math.round(Number(data.get("discount")) * 100),
      redemptionCap: Number(data.get("cap")),
    });
  }

  return (
    <article className={panel}>
      <div className="flex flex-wrap justify-between gap-2">
        <h2 className="text-lg font-semibold">{candidate.title}</h2>
        <p className="self-center text-sm capitalize text-slate-700">Rank {item.rank} · Version {item.version} · {item.status}</p>
      </div>
      <p className="mt-2 text-sm">{candidate.items.map((row) => row.name).join(" + ")} · {localDate(candidate.starts_at)} to {localDate(candidate.ends_at)} IST</p>
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Offer price" value={rupees(offerPrice)} />
        <Stat label="Unit cost" value={rupees(unitCost)} />
        <Stat label="Redemption cap" value={candidate.redemption_cap} />
        <Stat label="Audience" value={candidate.switchback_slots?.length ? "Public offer in treatment slots" : ({
          all_opted_in: "Opted-in customers", repeat: "Repeat buyers",
          recent_repeat: "Recent repeat buyers", lapsed: "Lapsed customers",
        }[candidate.segment] ?? candidate.segment)} />
      </dl>
      <SlotSchedule slots={candidate.switchback_slots ?? []} />
      <ForecastSummary forecast={forecast} />
      <details className="mt-3 rounded-lg border border-emerald-950/10 p-3 text-sm">
        <summary className="cursor-pointer font-medium">Evidence and assumptions</summary>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          {candidate.evidence.map((evidence) => (
            <li key={evidence.detail}>
              {evidence.detail}{" "}
              {evidence.source_url ? <a href={evidence.source_url} className="underline" target="_blank" rel="noreferrer">Public source</a>
                : <span className="text-slate-700">({evidence.source.replaceAll("_", " ")})</span>}
            </li>
          ))}
        </ul>
        <p className="mt-2">Assumed purchase chance without an offer {Math.round(candidate.assumptions.baseline_purchase_probability * 100)}% · additional purchase chance {Math.round(candidate.assumptions.incremental_purchase_probability * 100)}% · learning adjustment {candidate.assumptions.learning_preference}%.</p>
      </details>
      {item.status === "pending" && (
        <div className="mt-4 grid gap-3">
          <div className="flex flex-wrap items-end gap-2">
            <label className="text-sm">
              Synthetic outcome
              <select className={field} value={scenario} onChange={(event) => setScenario(event.target.value)}>
                <option value="profitable">Profitable response</option>
                <option value="loss">Profit loss with extra cost</option>
                <option value="inconclusive">Small sample</option>
              </select>
            </label>
            <button className={primary} disabled={busy} type="button" onClick={() => void decide("approve", { scenario })}>Approve and schedule</button>
            <button className={secondary} disabled={busy} type="button" onClick={() => void decide("reject")}>Reject</button>
          </div>
          <details className="rounded-lg border border-emerald-950/10 p-3 text-sm">
            <summary className="cursor-pointer font-medium">Edit offer</summary>
            <form className="mt-3 flex flex-wrap items-end gap-2" onSubmit={edit} key={item.version}>
              <label className="max-w-32">Discount (%)
                <input className={field} name="discount" type="number" min=".01" max="100" step=".01" defaultValue={candidate.discount_bps / 100} required />
              </label>
              <label className="max-w-36">Redemption cap
                <input className={field} name="cap" type="number" min="1" step="1" defaultValue={candidate.redemption_cap} required />
              </label>
              <button className={secondary} disabled={busy} type="submit">Save new version</button>
            </form>
          </details>
        </div>
      )}
      <CopyPreview merchantId={merchantId} kind="offer" reference={item.id} version={item.version} />
      <AuditTrail entries={item.audit} />
    </article>
  );
}

function CampaignCard({ merchantId, campaign, run, busy }: { merchantId: string; campaign: Campaign; run: Run; busy: boolean }) {
  const { result } = campaign;
  const slots = campaign.snapshot.candidate.switchback_slots ?? [];
  const switchback = slots.length > 0;
  const active = campaign.status === "scheduled" || campaign.status === "running";
  return (
    <article className={panel}>
      <h2 className="text-lg font-semibold">{campaign.snapshot.candidate.title}</h2>
      <p className="mt-1 text-sm text-slate-700">
        <span className="capitalize">{campaign.status}</span> · {switchback ? "Simulated time-slot switchback" : "Simulated delivery"} · Version {campaign.snapshot.version}
      </p>
      <p className="mt-1 text-sm">{localDate(campaign.starts_at)} to {localDate(campaign.ends_at)} IST</p>
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={switchback ? "Treatment slots" : "Treatment assigned"} value={campaign.treatment_count} />
        <Stat label={switchback ? "Control slots" : "Holdout assigned"} value={campaign.holdout_count} />
        <Stat label={switchback ? "Activated treatment slots" : "Simulated sends"} value={switchback ? campaign.activated_slots ?? 0 : campaign.delivered_count} />
        <Stat label="Budget at approval" value={rupees(campaign.budget_paise)} />
      </dl>
      <p className="mt-2 text-sm text-slate-700">Minimum sample {campaign.minimum_per_arm} {switchback ? "matched slot pairs." : "assigned buyers per group."}</p>
      <SlotSchedule slots={slots} />
      <ForecastSummary forecast={campaign.snapshot.forecast} />
      {result && (
        <section className="mt-3 rounded-lg border border-emerald-950/10 p-3">
          <h3 className="font-semibold">Measured synthetic outcome · <span className="capitalize">{result.outcome}</span></h3>
          <p className="mt-1 text-sm">{result.reason}</p>
          <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">
            <Stat label="Estimated total incremental profit" value={rupees(result.estimated_total_profit_paise)} />
            <Stat label="Estimated total incremental revenue" value={rupees(result.estimated_total_revenue_paise)} />
            <Stat label={switchback ? "Profit difference per slot" : "Profit difference per assigned buyer"}
              value={rupees(switchback ? result.difference_per_slot_paise ?? null : result.difference_per_customer_paise)} />
            <Stat label={switchback ? "95% interval per slot" : "95% interval per assigned buyer"}
              value={result.ci95_low_paise === null || result.ci95_high_paise === null ? "Unavailable" :
                `${rupees(result.ci95_low_paise)} to ${rupees(result.ci95_high_paise)}`} />
            <Stat label="Discount spend" value={rupees(result.discount_spend_paise)} />
            <Stat label="Redemptions" value={result.redemptions} />
          </dl>
          <p className="mt-3 text-sm font-medium">Next action</p>
          <p className="text-sm">{result.next_action}</p>
        </section>
      )}
      {active && (
        <div className="mt-3 flex flex-wrap gap-2">
          <button className={primary} disabled={busy} type="button"
            onClick={() => void run({ kind: "advance", target: campaign.ends_at }, "Demo clock advanced through the experiment.")}>Finish experiment</button>
          <button className={secondary} disabled={busy} type="button"
            onClick={() => void run({ kind: "stop", id: campaign.id }, "Campaign stopped.")}>Stop campaign</button>
        </div>
      )}
      <CopyPreview key={campaign.status} merchantId={merchantId} kind="campaign" reference={campaign.id} />
      <AuditTrail entries={campaign.audit} />
    </article>
  );
}

export function Workspace({ tab, merchant, profile, inbox, campaigns }: {
  tab: Tab; merchant: Merchant; profile: Profile; inbox: Inbox; campaigns: Campaign[];
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();
  const [demand, setDemand] = useState<Awaited<ReturnType<typeof getDemandForecast>>>();
  const [forecastBusy, setForecastBusy] = useState(false);
  const [backtest, setBacktest] = useState<Awaited<ReturnType<typeof getForecastBacktest>>>();
  const [backtestBusy, setBacktestBusy] = useState(false);
  const query = `?merchant=${encodeURIComponent(merchant.id)}`;

  async function run(action: Action, success: string) {
    setBusy(true);
    setNotice(undefined);
    try {
      const result = await runAction(merchant.id, action);
      setNotice(result.ok ? { error: false, message: success } : { error: true, message: result.error });
      if (result.ok) router.refresh();
    } catch {
      setNotice({ error: true, message: "The request failed. Try again." });
    } finally {
      setBusy(false);
    }
  }

  function advance(hours: number) {
    const target = Math.min(Date.parse(merchant.as_of) + hours * 3600000, Date.parse(merchant.available_through));
    return run({ kind: "advance", target: new Date(target).toISOString() }, "Demo clock advanced.");
  }

  return (
    <div className="mt-5 grid gap-4">
      <section className={panel} aria-labelledby="clock-title">
        <h2 id="clock-title" className="text-lg font-semibold">Demo clock</h2>
        <p className="mt-1 text-sm tabular-nums">{localDate(merchant.as_of)} IST · Synthetic demo</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <button className={secondary} type="button" disabled={busy || merchant.as_of === merchant.available_through}
            onClick={() => void advance(1)}>Advance one hour</button>
          <button className={secondary} type="button" disabled={busy || merchant.as_of === merchant.available_through}
            onClick={() => void advance(24)}>Advance one day</button>
          <button className={secondary} type="button" disabled={busy} onClick={() => {
            if (window.confirm(`Reset ${merchant.name}'s profile, clock and campaign history?`)) {
              void run({ kind: "reset" }, "This merchant was reset to its starting fixtures.");
            }
          }}>Reset merchant demo</button>
        </div>
      </section>
      {(notice || busy) && (
        <p role={notice?.error ? "alert" : "status"} className={`rounded-lg px-4 py-3 text-sm ${notice?.error ? "bg-amber-50 text-amber-950" : "bg-emerald-50 text-emerald-950"}`}>
          {notice?.message ?? "Working…"}
        </p>
      )}
      <Partner merchantId={merchant.id} />
      {tab === "today" && (
        <>
        <section className={panel}>
          <h2 className="text-lg font-semibold">Your growth partner</h2>
          <p className="mt-2 text-sm">I can forecast upcoming demand and help you review offers. Forecasts use synthetic demo orders and are estimates, not guaranteed sales.</p>
          <button className={`${primary} mt-3`} disabled={forecastBusy} onClick={async () => {
            setForecastBusy(true);
            try { setDemand(await getDemandForecast(merchant.id)); } finally { setForecastBusy(false); }
          }}>{forecastBusy ? "Forecasting… first load may take several minutes" : "Forecast the next 24 hours"}</button>
          {demand && !demand.ok && <p role="alert" className="mt-3 text-sm text-amber-800">{demand.error}</p>}
          {demand?.ok && <div className="mt-4 text-sm">
            <p>TimesFM 3.0 · {demand.data.history_hours} hours of synthetic history · Open periods only</p>
            <p className="mt-1">Orders are rounded estimates. P10–P90 is the model’s possible range, rounded outward; it is not a guarantee.</p>
            <div className="mt-2 max-h-64 overflow-auto"><table className="w-full text-left"><thead><tr><th>Open period (IST)</th><th>Estimated orders</th><th>P10–P90</th></tr></thead>
              <tbody>{demand.data.hours.filter(row => row.is_open).map(row => <tr key={row.starts_at}><td>{localDate(row.open_from ?? row.starts_at)}{row.open_until ? ` – ${time.format(new Date(row.open_until))}` : ""}</td><td>About {Math.round(row.orders)}</td><td>{Math.floor(row.p10)}–{Math.ceil(row.p90)}</td></tr>)}</tbody>
            </table></div>
            {!demand.data.hours.some(row => row.is_open) && <p className="mt-2">The store is closed throughout the forecast window.</p>}
            <p className="mt-3">Review the available offers under <Link className="underline" href={`${query}&tab=recommendations`}>Recommendations</Link>. Their profit estimates use a separate model.</p>
          </div>}
          <button className={`${secondary} mt-3 ml-2`} disabled={backtestBusy} onClick={async () => {
            setBacktestBusy(true);
            try { setBacktest(await getForecastBacktest(merchant.id)); } finally { setBacktestBusy(false); }
          }}>{backtestBusy ? "Checking past forecasts…" : "Check forecast accuracy"}</button>
          {backtest && !backtest.ok && <p role="alert" className="mt-2 text-sm text-amber-800">{backtest.error}</p>}
          {backtest?.ok && <p className="mt-2 text-sm">Last {backtest.data.days} days, {backtest.data.open_hours} open hours: TimesFM average error {backtest.data.timesfm_mae_orders ?? "unavailable"} orders/hour;
            same hour last week {backtest.data.weekly_naive_mae_orders ?? "unavailable"}. Model P10–P90 covered {backtest.data.p10_p90_coverage === null ? "an unavailable share of" : `${Math.round(backtest.data.p10_p90_coverage * 100)}% of`} observed hours. {backtest.data.note}</p>}
        </section>
        <section className={panel}>
          <h2 className="text-lg font-semibold">What to do next</h2>
          <ul className="mt-3 space-y-3 text-sm">
            <li><Link className="font-medium text-emerald-800 underline" href={`/business-profile${query}`}>Business profile</Link>{" "}
              {profile.category_id ? "· Category confirmed" : "· Confirm your category"}</li>
            <li><Link className="font-medium text-emerald-800 underline" href={`/growth-insights${query}`}>Growth insights</Link> · Inspect shopping patterns and category research</li>
            <li><Link className="font-medium text-emerald-800 underline" href={`${query}&tab=recommendations`}>Recommendations</Link>{" "}
              · {inbox.recommendations.filter(({ status }) => status === "pending").length} pending</li>
            <li><Link className="font-medium text-emerald-800 underline" href={`${query}&tab=campaigns`}>Campaigns</Link> · {campaigns.length} experiments</li>
          </ul>
        </section>
        </>
      )}
      {tab === "recommendations" && (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <button className={primary} type="button" disabled={busy}
              onClick={() => void run({ kind: "generate" }, "Recommendation ranking updated.")}>Generate recommendations</button>
            <button className={secondary} type="button" disabled={busy}
              onClick={() => void run({ kind: "generate", explore: true }, "Exploration selected an eligible offer for review.")}>
              Explore eligible offers
            </button>
          </div>
          {inbox.recommendations.map((item) => <OfferCard key={`${item.id}:${item.version}`} merchantId={merchant.id} item={item} run={run} busy={busy} />)}
          {inbox.blocked.length > 0 && (
            <details className={panel} open={!inbox.recommendations.length}>
              <summary className="cursor-pointer font-semibold">{inbox.recommendations.length ? "Eligibility checks" : "Why no offer is available"}</summary>
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{inbox.blocked.map((issue) => <li key={issue}>{issue}</li>)}</ul>
            </details>
          )}
        </>
      )}
      {tab === "campaigns" && (
        campaigns.length ? campaigns.map((campaign) => <CampaignCard key={campaign.id} merchantId={merchant.id} campaign={campaign} run={run} busy={busy} />)
          : <p className={panel}>Approve a recommendation to schedule the first campaign.</p>
      )}
      {tab === "guardrails" && (
        <section className={panel}>
          <h2 className="text-lg font-semibold">Current offer limits</h2>
          <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Maximum discount" value={`${profile.guardrails.max_discount_bps / 100}%`} />
            <Stat label="Minimum contribution margin" value={`${profile.guardrails.min_margin_bps / 100}%`} />
            <Stat label="Campaign budget" value={rupees(profile.guardrails.budget_paise)} />
            <Stat label="Maximum redemptions" value={profile.guardrails.redemption_cap} />
          </dl>
          <dl className="mt-3 grid grid-cols-2 gap-3">
            <Stat label="Offer hours" value="09:00–20:00 IST within operating hours" />
            <Stat label="Exposure limit" value="2 simulated offers per buyer in 7 days" />
          </dl>
          <Link className="mt-3 inline-block text-sm font-medium text-emerald-800 underline" href={`/business-profile${query}#offer-limits`}>Edit offer limits</Link>
        </section>
      )}
    </div>
  );
}
