import Link from "next/link";
import { api } from "../api-client";
import type { Profile } from "../business-profile/types";
import { Workspace } from "./workspace";
import { AutoRefresh } from "./auto-refresh";
import { Partner } from "./agent-partner";
import { GrowthScorecard, type Scorecard } from "./scorecard";
import type { Campaign, Inbox, Merchant, Tab } from "./types";

export const dynamic = "force-dynamic";
const tabNames: Record<Tab, string> = {
  today: "Overview", recommendations: "Offers", campaigns: "Campaigns", guardrails: "Offer limits",
  partner: "Ask Partner",
  scorecard: "Business performance",
};

async function load(merchantId: string | undefined, tab: Tab) {
  const merchants = await api<Merchant[]>("/demo/merchants");
  const merchant = merchants.find((entry) => entry.id === merchantId) ?? merchants[0];
  if (!merchant) return { merchants };
  const path = `/merchants/${encodeURIComponent(merchant.id)}`;
  const [profile, inbox, campaigns, scorecard, csvSync] = await Promise.all([
    api<Profile>(`${path}/profile`),
    api<Inbox>(`${path}/recommendations`),
    api<Campaign[]>(`${path}/campaigns`),
    tab === "scorecard" || tab === "today" ? api<Scorecard>(`${path}/scorecard`) : null,
    api<{ enabled: boolean; error: string | null; files: { resource: string; synced_at: string | null }[] }>(`${path}/csv-sync`),
  ]);
  return { merchants, merchant, profile, inbox, campaigns, scorecard, csvSync };
}

export default async function TodayPage({ searchParams }: {
  searchParams: Promise<{ merchant?: string; tab?: string }>;
}) {
  const { merchant, tab: rawTab } = await searchParams;
  const tab = rawTab && Object.hasOwn(tabNames, rawTab) ? rawTab as Tab : "today";
  const data = await load(merchant, tab).catch((error: Error) => ({ error: error.message }));
  const selected = "merchant" in data ? data.merchant?.id : undefined;
  const merchantQuery = selected ? `?merchant=${encodeURIComponent(selected)}` : "";

  const icons: Record<Tab, string> = { today: "◫", recommendations: "✧", campaigns: "◉", guardrails: "◇", partner: "✳", scorecard: "↗" };
  return (
    <div className="app-shell">
      <AutoRefresh />
      <aside className="app-sidebar">
        <Link href="/" className="brand"><span className="brand-mark">✳</span><span>merchant<span>mind</span><small>YOUR GROWTH PARTNER</small></span></Link>
        <div className="sidebar-heading">WORKSPACE</div>
        <nav className="side-nav" aria-label="Merchant workspace">
          {(Object.keys(tabNames) as Tab[]).map(name => <Link key={name} href={`?merchant=${encodeURIComponent(selected ?? "")}&tab=${name}`} aria-current={name === tab ? "page" : undefined}><span className="nav-icon">{icons[name]}</span>{tabNames[name]}{name === "partner" && <span className="nav-new">AI</span>}</Link>)}
        </nav>
        <div className="sidebar-heading">MANAGE</div>
        <nav className="side-nav"><Link href={`/business-profile${merchantQuery}`}><span className="nav-icon">▤</span>Business profile</Link><Link href={`/growth-insights${merchantQuery}`}><span className="nav-icon">◷</span>Growth insights</Link></nav>
        <div className="sidebar-bottom"><span className="status-dot" />Demo workspace<small>Synthetic business data</small></div>
      </aside>
      <main className="app-main">
        <div className="topline"><span>WORKSPACE <span className="topline-slash">/</span> {tabNames[tab].toUpperCase()}</span><span className="topline-badge"><span className="status-dot" /> Demo data</span></div>
        <div className="page-content">
        <div className="page-heading"><div><p className="eyebrow">{tab === "today" ? "YOUR BUSINESS, AT A GLANCE" : "YOUR GROWTH WORKSPACE"}</p><h1>{tab === "today" ? "Make your next move." : tabNames[tab]}</h1><p>{tab === "recommendations" ? "Ideas tailored to your business, ready for your review." : tab === "today" ? "A little clarity for the big picture." : "Everything you need, in one place."}</p></div><span className="heading-icon">✳</span></div>
        {"error" in data ? (
          <p role="alert" className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-950">{data.error}</p>
        ) : (
          <>
            {data.csvSync?.error && <p className="mt-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-950" role="alert">
              {data.csvSync.error}
            </p>}
            <details className="merchant-picker">
              <summary>{data.merchant?.name ?? "Choose a business"} <span>⌄</span></summary>
            <nav className="mt-3 flex flex-wrap gap-2" aria-label="Demo merchants">
              {data.merchants.map(({ id, name }) => (
                <Link key={id} href={`?merchant=${encodeURIComponent(id)}&tab=${tab}`}
                  aria-current={id === selected ? "true" : undefined}
                  className="rounded-lg border border-emerald-900/20 bg-white px-3 py-2 text-sm font-medium aria-[current=true]:bg-emerald-900 aria-[current=true]:text-white">
                  {name}
                </Link>
              ))}
            </nav>
            </details>
            {data.merchant && data.profile && data.inbox && data.campaigns ? (
              <>
                {tab === "partner" ? <div className="mt-5"><Partner key={data.merchant.id} merchantId={data.merchant.id} /></div> :
                  tab === "scorecard" && data.scorecard ? <GrowthScorecard scorecard={data.scorecard} /> :
                  <Workspace key={data.merchant.id} tab={tab} merchant={data.merchant}
                    profile={data.profile} inbox={data.inbox} campaigns={data.campaigns} scorecard={data.scorecard} />}
              </>
            ) : (
              <p className="mt-5">Seed the local demo to start a merchant journey.</p>
            )}
          </>
        )}
        </div>
      </main>
    </div>
  );
}
