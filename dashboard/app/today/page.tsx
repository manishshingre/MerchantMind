import Link from "next/link";
import { api } from "../api-client";
import type { Profile } from "../business-profile/types";
import { Workspace } from "./workspace";
import { Partner } from "./partner";
import { GrowthScorecard, type Scorecard } from "./scorecard";
import type { Campaign, Inbox, Merchant, Tab } from "./types";

export const dynamic = "force-dynamic";
const tabNames: Record<Tab, string> = {
  today: "Today", recommendations: "Recommendations", campaigns: "Campaigns", guardrails: "Guardrails",
  partner: "Ask Partner",
  scorecard: "Growth Scorecard",
};

async function load(merchantId: string | undefined, tab: Tab) {
  const merchants = await api<Merchant[]>("/demo/merchants");
  const merchant = merchants.find((entry) => entry.id === merchantId) ?? merchants[0];
  if (!merchant) return { merchants };
  const path = `/merchants/${encodeURIComponent(merchant.id)}`;
  const [profile, inbox, campaigns, scorecard] = await Promise.all([
    api<Profile>(`${path}/profile`),
    api<Inbox>(`${path}/recommendations`),
    api<Campaign[]>(`${path}/campaigns`),
    tab === "scorecard" ? api<Scorecard>(`${path}/scorecard`) : null,
  ]);
  return { merchants, merchant, profile, inbox, campaigns, scorecard };
}

export default async function TodayPage({ searchParams }: {
  searchParams: Promise<{ merchant?: string; tab?: string }>;
}) {
  const { merchant, tab: rawTab } = await searchParams;
  const tab = rawTab && Object.hasOwn(tabNames, rawTab) ? rawTab as Tab : "today";
  const data = await load(merchant, tab).catch((error: Error) => ({ error: error.message }));
  const selected = "merchant" in data ? data.merchant?.id : undefined;
  const merchantQuery = selected ? `?merchant=${encodeURIComponent(selected)}` : "";

  return (
    <>
      <header className="border-b border-emerald-950/10 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-5 py-5 sm:px-8">
          <Link href="/" className="text-lg font-bold tracking-tight">MerchantMind</Link>
          <nav aria-label="Dashboard" className="flex flex-wrap gap-4 text-sm font-medium text-emerald-800">
            <Link href={`/business-profile${merchantQuery}`}>Business profile</Link>
            <Link href={`/growth-insights${merchantQuery}`}>Growth insights</Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-8 sm:px-8">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">{tabNames[tab]}</h1>
        {"error" in data ? (
          <p role="alert" className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-950">{data.error}</p>
        ) : (
          <>
            <nav className="mt-4 flex flex-wrap gap-2" aria-label="Demo merchants">
              {data.merchants.map(({ id, name }) => (
                <Link key={id} href={`?merchant=${encodeURIComponent(id)}&tab=${tab}`}
                  aria-current={id === selected ? "true" : undefined}
                  className="rounded-lg border border-emerald-900/20 bg-white px-3 py-2 text-sm font-medium aria-[current=true]:bg-emerald-900 aria-[current=true]:text-white">
                  {name}
                </Link>
              ))}
            </nav>
            {data.merchant && data.profile && data.inbox && data.campaigns ? (
              <>
                <nav className="mt-4 flex flex-wrap gap-4 border-b border-emerald-950/10 text-sm font-medium" aria-label="Merchant workspace">
                  {Object.entries(tabNames).map(([name, label]) => (
                    <Link key={name} href={`?merchant=${encodeURIComponent(data.merchant.id)}&tab=${name}`}
                      aria-current={name === tab ? "page" : undefined}
                      className="border-b-2 border-transparent pb-2 text-slate-700 aria-[current=page]:border-emerald-800 aria-[current=page]:text-emerald-900">
                      {label}
                    </Link>
                  ))}
                </nav>
                {tab === "partner" ? <Partner key={data.merchant.id} merchantId={data.merchant.id} /> :
                  tab === "scorecard" && data.scorecard ? <GrowthScorecard scorecard={data.scorecard} /> :
                  <Workspace key={data.merchant.id} tab={tab} merchant={data.merchant}
                    profile={data.profile} inbox={data.inbox} campaigns={data.campaigns} />}
              </>
            ) : (
              <p className="mt-5">Seed the local demo to start a merchant journey.</p>
            )}
          </>
        )}
      </main>
    </>
  );
}
