import Link from "next/link";
import { api } from "../api-client";
import { ProfileForm } from "./profile-form";
import type { DemoMerchant, Profile, Taxonomy } from "./types";

export const dynamic = "force-dynamic";

async function loadProfile(merchantId?: string) {
  const merchants = await api<DemoMerchant[]>("/demo/merchants");
  const selected = merchants.find(({ id }) => id === merchantId) ?? merchants[0];
  if (!selected) return { merchants };

  const [profile, taxonomy] = await Promise.all([
    api<Profile>(`/merchants/${encodeURIComponent(selected.id)}/profile`),
    api<Taxonomy>("/taxonomy"),
  ]);
  return { merchants, profile, taxonomy };
}

export default async function BusinessProfilePage({ searchParams }: {
  searchParams: Promise<{ merchant?: string }>;
}) {
  const { merchant } = await searchParams;
  const data = await loadProfile(merchant).catch((error: Error) => ({ error: error.message }));
  const selected = "profile" in data ? data.profile?.merchant_id : undefined;

  return (
    <>
      <header className="border-b border-emerald-950/10 bg-white">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-5 sm:px-8">
          <Link href="/" className="text-lg font-bold tracking-tight">MerchantMind</Link>
          <nav aria-label="Dashboard" className="flex flex-wrap justify-end gap-x-4 gap-y-1 text-sm font-medium text-emerald-800">
            <Link href={selected ? `/today?merchant=${encodeURIComponent(selected)}` : "/today"}>Today</Link>
            <Link href="/">System status</Link>
            <Link href={selected ? `/growth-insights?merchant=${encodeURIComponent(selected)}` : "/growth-insights"}>
              Growth insights
            </Link>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
        <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Business profile</h1>
        {"error" in data ? (
          <p role="alert" className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-950">{data.error}</p>
        ) : (
          <>
            <nav aria-label="Demo merchants" className="mt-5 flex flex-wrap gap-2">
              {data.merchants.map(({ id, name }) => (
                <Link
                  key={id}
                  href={`?merchant=${id}`}
                  aria-current={id === data.profile?.merchant_id ? "page" : undefined}
                  className="rounded-lg border border-emerald-900/20 bg-white px-3 py-2 text-sm font-medium aria-[current=page]:bg-emerald-900 aria-[current=page]:text-white"
                >
                  {name}
                </Link>
              ))}
            </nav>
            {data.profile && data.taxonomy ? (
              <ProfileForm key={data.profile.merchant_id} initial={data.profile} taxonomy={data.taxonomy} />
            ) : (
              <p className="mt-5">Seed the local demo to edit a business profile.</p>
            )}
          </>
        )}
      </main>
    </>
  );
}
