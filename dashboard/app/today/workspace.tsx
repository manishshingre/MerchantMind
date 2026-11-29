"use client";

import { CopyPreview } from "./copy-preview";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState, type FormEvent } from "react";
import type { Profile } from "../business-profile/types";
import { getDemandForecast, getForecastBacktest, getResponseTransactions, runAction } from "./actions";
import { Partner } from "./agent-partner";
import type { Scorecard } from "./scorecard";
import type { Audit, Campaign, Forecast, Inbox, Merchant, Recommendation, SwitchbackSlot, Tab } from "./types";

const panel = "dashboard-card min-w-0 rounded-2xl border border-emerald-950/8 bg-white p-5 sm:p-6";
const primary = "rounded-xl bg-[#654bb4] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#503994] disabled:opacity-60";
const secondary = "rounded-xl border border-[#dedbe9] bg-white px-4 py-2.5 text-sm font-semibold text-[#39334e] hover:bg-[#f3f0ff] disabled:opacity-60";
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
      <h3 className="text-sm font-semibold">Estimated outcome</h3>
      <dl className="mt-2 grid grid-cols-2 gap-3 md:grid-cols-3">
        <Stat label="Extra profit" value={rupees(forecast.incremental_profit_paise)} />
        <Stat label="Maximum offer cost" value={rupees(forecast.maximum_cost_paise)} />
      </dl>
      <details className="mt-3 text-sm"><summary className="cursor-pointer">See estimate details</summary>
        <p className="mt-2">Extra sales: {rupees(forecast.incremental_revenue_paise)} · Chance of positive profit: {Math.round(forecast.positive_profit_probability * 100)}%</p>
        <p>Possible profit range: {rupees(forecast.p10_profit_paise)} to {rupees(forecast.p90_profit_paise)}. This is an estimate, not a guarantee.</p>
      </details>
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
  const [scenario, setScenario] = useState("synthetic");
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
    <article className={`${panel} offer-card`}>
      <div className="offer-kicker"><span>✳</span> AGENT RECOMMENDATION <span className="offer-kicker-line" /> <span>0{item.rank}</span></div>
      <div className="flex flex-wrap justify-between gap-2">
        <h2 className="text-lg font-semibold">{candidate.title}</h2>
        <p className="offer-status">{item.status === "pending" ? "●  Needs your review" : item.status}</p>
      </div>
      <p className="mt-2 text-sm">{candidate.items.map((row) => row.name).join(" + ")} · {localDate(candidate.starts_at)} to {localDate(candidate.ends_at)} IST</p>
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Offer price" value={rupees(offerPrice)} />
        <Stat label="Maximum uses" value={candidate.redemption_cap} />
        <Stat label="Audience" value={candidate.switchback_slots?.length ? "Public offer in treatment slots" : ({
          all_opted_in: "Opted-in customers", repeat: "Repeat buyers",
          recent_repeat: "Recent repeat buyers", lapsed: "Lapsed customers",
        }[candidate.segment] ?? candidate.segment)} />
      </dl>
      <details className="mt-3 text-sm"><summary className="cursor-pointer">Offer details</summary>
        <p className="mt-2">Item cost: {rupees(unitCost)} · Offer version {item.version}</p>
        <SlotSchedule slots={candidate.switchback_slots ?? []} />
      </details>
      <ForecastSummary forecast={forecast} />
      {candidate.evidence.filter(e => e.detail.includes("recorded offer transactions")).map(e =>
        <p key={e.detail} className="mt-3 rounded-lg bg-blue-50 p-3 text-sm text-blue-950"><strong>Learning:</strong> {e.detail.split("; ")[0]}. The response estimate now uses this result.</p>)}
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
            <button className={primary} disabled={busy} type="button" onClick={() => void decide("approve", { scenario })}>Approve and schedule</button>
            <button className={secondary} disabled={busy} type="button" onClick={() => void decide("reject")}>Reject</button>
          </div>
          <details className="text-sm"><summary className="cursor-pointer">Demo outcome settings</summary>
            <label className="mt-2 block max-w-56">
              Synthetic outcome
              <select className={field} value={scenario} onChange={(event) => setScenario(event.target.value)}>
                <option value="synthetic">Generate demo purchases</option>
                <option value="profitable">Profitable response</option>
                <option value="loss">Profit loss with extra cost</option>
                <option value="inconclusive">Small sample</option>
                <option value="observed">Use recorded transactions</option>
              </select>
            </label>
          </details>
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
  const [transactions, setTransactions] = useState<Awaited<ReturnType<typeof getResponseTransactions>>>();
  const [selected, setSelected] = useState<number[]>(campaign.observed_transaction_ids ?? []);
  const { result } = campaign;
  const slots = campaign.snapshot.candidate.switchback_slots ?? [];
  const switchback = slots.length > 0;
  const active = campaign.status === "scheduled" || campaign.status === "running";
  return (
    <article className={panel}>
      <h2 className="text-lg font-semibold">{campaign.snapshot.candidate.title}</h2>
      <p className="mt-1 text-sm text-slate-700">
        <span className="capitalize">{campaign.status}</span> · {campaign.scenario === "synthetic" ? "Synthetic demo" : "Demo campaign"}
      </p>
      <p className="mt-1 text-sm">{localDate(campaign.starts_at)} to {localDate(campaign.ends_at)} IST</p>
      <dl className="mt-3 grid grid-cols-2 gap-3">
        <Stat label="Budget" value={rupees(campaign.budget_paise)} />
        <Stat label={switchback ? "Offer slots" : "Simulated sends"} value={switchback ? campaign.activated_slots ?? 0 : campaign.delivered_count} />
      </dl>
      <details className="mt-3 text-sm"><summary className="cursor-pointer">Campaign details</summary>
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={switchback ? "Treatment slots" : "Treatment assigned"} value={campaign.treatment_count} />
        <Stat label={switchback ? "Control slots" : "Holdout assigned"} value={campaign.holdout_count} />
        <Stat label={switchback ? "Activated treatment slots" : "Simulated sends"} value={switchback ? campaign.activated_slots ?? 0 : campaign.delivered_count} />
        <Stat label="Budget at approval" value={rupees(campaign.budget_paise)} />
      </dl>
      <p className="mt-2 text-sm text-slate-700">Minimum sample {campaign.minimum_per_arm} {switchback ? "matched slot pairs." : "assigned buyers per group."}</p>
      <SlotSchedule slots={slots} />
      </details>
      <ForecastSummary forecast={campaign.snapshot.forecast} />
      {result && (
        <section className="mt-3 rounded-lg border border-emerald-950/10 p-3">
          <h3 className="font-semibold">{campaign.scenario === "synthetic" ? "Synthetic campaign result" : campaign.scenario === "observed" ? "Comparison from recorded sales" : "Simulated demo result"} · <span className="capitalize">{result.outcome}</span></h3>
          <p className="mt-1 text-sm">{result.reason}</p>
          <dl className="mt-3 grid grid-cols-2 gap-3">
            <Stat label="Estimated extra profit" value={rupees(result.estimated_total_profit_paise)} />
            <Stat label="Offers used" value={campaign.scenario === "observed" ? (campaign.observed_transaction_ids === null ? "Not confirmed" : campaign.observed_transaction_ids?.length ?? "Not confirmed") : result.redemptions} />
          </dl>
          <details className="mt-3 text-sm"><summary className="cursor-pointer">Measurement details</summary>
          <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">
            <Stat label="Estimated extra sales" value={rupees(result.estimated_total_revenue_paise)} />
            <Stat label={switchback ? "Profit difference per slot" : "Profit difference per assigned buyer"}
              value={rupees(switchback ? result.difference_per_slot_paise ?? null : result.difference_per_customer_paise)} />
            <Stat label={switchback ? "95% interval per slot" : "95% interval per assigned buyer"}
              value={result.ci95_low_paise === null || result.ci95_high_paise === null ? "Unavailable" :
                `${rupees(result.ci95_low_paise)} to ${rupees(result.ci95_high_paise)}`} />
            <Stat label="Discount spend" value={rupees(result.discount_spend_paise)} />
            <Stat label="Redemptions" value={result.redemptions} />
          </dl>
          </details>
          <p className="mt-3 text-sm font-medium">Next action</p>
          <p className="text-sm">{result.next_action}</p>
        </section>
      )}
      {campaign.scenario === "synthetic" && campaign.status === "completed" && !switchback && <section className="mt-3 rounded-lg bg-blue-50 p-4 text-sm"><p className="font-semibold">{campaign.observed_transaction_ids?.length ?? 0} synthetic purchases</p><p className="mt-1">The agent uses these simulated responses when planning your next offer.</p>
        <button type="button" className={`${secondary} mt-2`} onClick={async () => setTransactions(await getResponseTransactions(merchantId, campaign.id))}>Show purchases</button>
        {transactions?.ok && <ul className="mt-2 space-y-1">{transactions.data.filter(row => campaign.observed_transaction_ids?.includes(row.id)).map(row => <li key={row.id}>Transaction {row.id} · {row.customer_id} · {localDate(row.occurred_at)}</li>)}</ul>}
        {transactions && !transactions.ok && <p role="alert">{transactions.error}</p>}
        <Link className="ml-3 inline-block font-medium text-emerald-800 underline" href={`?merchant=${encodeURIComponent(merchantId)}&tab=recommendations`}>Plan next offer</Link>
      </section>}
      {campaign.scenario === "observed" && campaign.status === "completed" && !switchback && <section className="mt-4 rounded-lg bg-slate-50 p-4 text-sm">
        <h3 className="font-semibold">Record offer responses</h3>
        <p className="mt-1">Select confirmed redemptions, or confirm zero.</p>
        {campaign.observed_transaction_ids !== null && <p className="mt-2 font-medium">{campaign.observed_transaction_ids?.length ?? 0} redeemed · Learning saved</p>}
        <button type="button" className={`${secondary} mt-3`} onClick={async () => setTransactions(await getResponseTransactions(merchantId, campaign.id))}>Find customer transactions</button>
        {transactions && !transactions.ok && <p role="alert" className="mt-2 text-amber-800">{transactions.error}</p>}
        {transactions?.ok && <div className="mt-3 space-y-2">
          {transactions.data.length === 0 && <p>No delivered customer transactions were found during this campaign.</p>}
          {transactions.data.map(row => <label key={row.id} className="block"><input type="checkbox" checked={selected.includes(row.id)} onChange={event => setSelected(event.target.checked ? [...selected, row.id] : selected.filter(id => id !== row.id))} /> {` Transaction ${row.id} · ${row.customer_id} · ${localDate(row.occurred_at)}`}</label>)}
          <button type="button" className={primary} disabled={busy} onClick={() => void run({ kind: "responses", id: campaign.id, transactionIds: selected }, "Responses saved. New offers will use this evidence.")}>Confirm {selected.length} response{selected.length === 1 ? "" : "s"}</button>
        </div>}
      </section>}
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

export function Workspace({ tab, merchant, profile, inbox, campaigns, scorecard }: {
  tab: Tab; merchant: Merchant; profile: Profile; inbox: Inbox; campaigns: Campaign[]; scorecard: Scorecard | null;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<{ error: boolean; message: string }>();
  const [demand, setDemand] = useState<Awaited<ReturnType<typeof getDemandForecast>>>();
  const [forecastBusy, setForecastBusy] = useState(false);
  const [backtest, setBacktest] = useState<Awaited<ReturnType<typeof getForecastBacktest>>>();
  const [backtestBusy, setBacktestBusy] = useState(false);
  const query = `?merchant=${encodeURIComponent(merchant.id)}`;
  const pending = inbox.recommendations.filter(({ status }) => status === "pending").length;
  const activeCampaigns = campaigns.filter(({ status }) => status === "scheduled" || status === "running").length;
  const lastLearning = campaigns.find(c => ["observed", "synthetic"].includes(c.scenario) && c.observed_transaction_ids != null);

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
      <details className="order-last rounded-xl border border-emerald-950/10 bg-white p-4 text-sm">
        <summary className="cursor-pointer font-medium text-slate-600">Demo controls</summary>
      <section className="pt-3" aria-labelledby="clock-title">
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
      </details>
      {(notice || busy) && (
        <p role={notice?.error ? "alert" : "status"} className={`rounded-lg px-4 py-3 text-sm ${notice?.error ? "bg-amber-50 text-amber-950" : "bg-emerald-50 text-emerald-950"}`}>
          {notice?.message ?? "Working…"}
        </p>
      )}
      {tab === "today" && (
        <>
        <p className="text-sm text-slate-500">Your business at a glance · Synthetic demo data</p>
        <div className="grid gap-4 sm:grid-cols-3">
          <div className={panel}><div className="flex items-center justify-between"><p className="text-sm font-medium text-slate-600">Sales growth</p><span aria-hidden="true" className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-50 text-lg text-emerald-700">↗</span></div><p className="mt-4 text-4xl font-semibold tracking-tight tabular-nums">{scorecard?.metrics.revenue_growth?.value == null ? "—" : `${(scorecard.metrics.revenue_growth.value / 100).toLocaleString("en-IN", { maximumFractionDigits: 1 })}%`}</p><p className="mt-2 text-xs text-slate-500">All sales · last 28 days vs previous 28 days</p>
            {scorecard?.metrics.revenue_growth?.denominator != null && scorecard.metrics.revenue_growth.numerator != null && <details className="mt-2 text-xs text-slate-600"><summary className="cursor-pointer">Why?</summary><p className="mt-1">Sales were {rupees(scorecard.metrics.revenue_growth.denominator + scorecard.metrics.revenue_growth.numerator)} vs {rupees(scorecard.metrics.revenue_growth.denominator)} in the previous 28 days.</p></details>}
          </div>
          <div className={panel}><div className="flex items-center justify-between"><p className="text-sm font-medium text-slate-600">Offers to review</p><span aria-hidden="true" className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-50 text-lg text-amber-700">✳</span></div><p className="mt-4 text-4xl font-semibold tracking-tight tabular-nums">{pending}</p><p className="mt-2 text-xs text-slate-500">Waiting for your decision</p></div>
          <div className={panel}><div className="flex items-center justify-between"><p className="text-sm font-medium text-slate-600">Active campaigns</p><span aria-hidden="true" className="flex h-9 w-9 items-center justify-center rounded-xl bg-blue-50 text-lg text-blue-700">◉</span></div><p className="mt-4 text-4xl font-semibold tracking-tight tabular-nums">{activeCampaigns}</p><p className="mt-2 text-xs text-slate-500">{campaigns.length ? "Scheduled or running" : "No campaigns yet"}</p></div>
        </div>
        <section className="hero-surface relative overflow-hidden rounded-3xl p-6 text-white sm:p-8">
          <div className="hero-orbit" /><div className="relative max-w-xl">
          <p className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/10 px-3 py-1.5 text-xs font-semibold tracking-wide text-violet-100"><span className="text-violet-200">✳</span> YOUR NEXT MOVE</p>
          <h2 className="mt-4 text-2xl font-semibold tracking-tight sm:text-3xl">{!profile.category_id ? "Tell us about your business" : pending ? `Review ${pending === 1 ? "your suggested offer" : `${pending} suggested offers`}` : "Find your next growth opportunity"}</h2>
          <p className="mt-2 max-w-lg text-sm leading-6 text-emerald-100/90">{!profile.category_id ? "Confirm your business category to get relevant suggestions." : pending ? "Check the price, estimated profit and offer cost before you decide." : "Get a suggested offer based on your business data."}</p>
          <Link className="mt-5 inline-flex items-center gap-3 rounded-xl bg-[#dbd1ff] px-4 py-2.5 text-sm font-bold text-[#292045] hover:bg-white" href={!profile.category_id ? `/business-profile${query}` : `${query}&tab=recommendations`}>{!profile.category_id ? "Complete business profile" : pending ? "Review offers" : "Explore offers"}<span aria-hidden="true">↗</span></Link></div>
        </section>
        {lastLearning && <section className="rounded-xl border border-blue-200 bg-blue-50 p-4 text-sm"><p className="font-semibold">Agent learning</p><p className="mt-1">{lastLearning.observed_transaction_ids?.length} {lastLearning.scenario === "synthetic" ? "synthetic purchases" : "redemptions"} from {lastLearning.delivered_count} delivered offers.</p><p className="mt-1">Next: generate offers to use this result.</p><Link className="mt-2 inline-block font-medium underline" href={`${query}&tab=recommendations`}>See offers</Link></section>}
        <Partner merchantId={merchant.id} />
        <details className={panel}>
          <summary className="cursor-pointer font-semibold">Demand forecast</summary>
          <p className="mt-2 text-sm text-slate-600">Estimate orders for the next 24 hours using your demo sales history.</p>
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
        </details>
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
          {inbox.recommendations.slice(0, 1).map((item) => <OfferCard key={`${item.id}:${item.version}`} merchantId={merchant.id} item={item} run={run} busy={busy} />)}
          {inbox.recommendations.length > 1 && <details><summary className="cursor-pointer text-sm font-medium">See {inbox.recommendations.length - 1} more offers</summary><div className="mt-3 grid gap-4">{inbox.recommendations.slice(1).map(item => <OfferCard key={`${item.id}:${item.version}`} merchantId={merchant.id} item={item} run={run} busy={busy} />)}</div></details>}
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
