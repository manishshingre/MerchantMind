"use client";

import { useState, type FormEvent } from "react";
import { objectiveLabels } from "../objectives";
import { confirmCategory, saveProfile, suggestCategory } from "./actions";
import type { CatalogueItem, OperatingHours, Profile, ProfileEdit, Taxonomy } from "./types";

const days = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
const section = "min-w-0 rounded-xl border border-emerald-950/10 bg-white p-4 sm:p-6";
const input = "mt-1 block w-full min-w-0 rounded-md border border-emerald-950/25 bg-white px-2.5 py-2 text-sm focus-visible:outline-2 focus-visible:outline-emerald-800";
const secondary = "rounded-md border border-emerald-900/30 px-3 py-2 text-sm font-medium hover:bg-emerald-50 disabled:opacity-50";
const primary = "rounded-md bg-emerald-900 px-3 py-2 text-sm font-medium text-white hover:bg-emerald-800 disabled:opacity-50";

function NumberInput({ name, value, step = 1, max }: {
  name: string; value: number | string; step?: number; max: number;
}) {
  return <input className={input} name={name} type="number" min={0} max={max} step={step} defaultValue={value} required />;
}

function HoursRow({ weekday, hours }: { weekday: number; hours?: OperatingHours }) {
  const [open, setOpen] = useState(Boolean(hours));
  return (
    <div className="grid gap-2 border-t border-emerald-950/10 py-3 sm:grid-cols-4 sm:items-end">
      <label className="self-center text-sm font-medium">
        <input
          className="mr-2 accent-emerald-900"
          type="checkbox"
          name={`open-${weekday}`}
          checked={open}
          onChange={(event) => setOpen(event.target.checked)}
        />
        {days[weekday]} <span className="font-normal text-slate-600">{open ? "open" : "closed"}</span>
      </label>
      <div className="contents">
        <label className="text-sm">
          Opens
          <input className={input} name={`opens-${weekday}`} type="time" step={1}
            defaultValue={hours?.opens_at ?? "09:00"} disabled={!open} required={open} />
        </label>
        <label className="text-sm">
          Closes
          <input className={input} name={`closes-${weekday}`} type="time" step={1}
            defaultValue={hours?.closes_at ?? "18:00"} disabled={!open} required={open} />
        </label>
        <label className="text-sm">
          Capacity per hour
          <input className={input} name={`capacity-${weekday}`} type="number" min={1} max={100000}
            defaultValue={hours?.capacity_per_hour ?? 1} disabled={!open} required={open} />
        </label>
      </div>
    </div>
  );
}

function ItemRow({ item, remove }: {
  item: CatalogueItem; remove?: () => void;
}) {
  const [price, setPrice] = useState(item.price_paise / 100);
  const [cost, setCost] = useState(item.cost_paise === null ? NaN : item.cost_paise / 100);
  return (
    <div className="grid grid-cols-2 items-end gap-2 border-t border-emerald-950/10 py-3 sm:grid-cols-[2fr_1.2fr_1fr_1fr_auto]">
      <label className="col-span-2 text-sm sm:col-span-1">
        Name
        <input className={input} name={`${item.id}-name`} defaultValue={item.name} maxLength={120} required />
      </label>
      <label className="text-sm">
        Type
        <select className={input} name={`${item.id}-kind`} defaultValue={item.kind}>
          <option value="product">Product</option>
          <option value="service">Service</option>
        </select>
      </label>
      <label className="text-sm">
        Price (₹)
        <input className={input} name={`${item.id}-price`} type="number" min={0} max={20000000} step=".01"
          defaultValue={price} onChange={(event) => setPrice(event.target.valueAsNumber)} required />
      </label>
      <label className="text-sm">
        Cost (₹, if known)
        <input className={input} name={`${item.id}-cost`} type="number" min={0} max={20000000} step=".01"
          defaultValue={Number.isFinite(cost) ? cost : ""} onChange={(event) => setCost(event.target.valueAsNumber)} />
      </label>
      <div className="min-w-21 self-end pb-2 text-sm text-slate-700">
        <span className="block">Margin</span>
        <span>{price > 0 && Number.isFinite(cost) ? `${((price - cost) / price * 100).toFixed(1)}%` : "—"}</span>
        {remove && <button className="ml-2 underline" type="button" onClick={remove}>Remove</button>}
      </div>
    </div>
  );
}

function readDraft(form: FormData, version: number, items: CatalogueItem[]): ProfileEdit {
  const get = (name: string) => String(form.get(name) ?? "");
  const number = (name: string, scale = 1) => Math.round(Number(get(name)) * scale);
  const operating_hours = days.flatMap((_, weekday) => form.has(`open-${weekday}`) ? [{
    weekday,
    opens_at: get(`opens-${weekday}`),
    closes_at: get(`closes-${weekday}`),
    capacity_per_hour: number(`capacity-${weekday}`),
  }] : []);

  return {
    version,
    description: get("description"),
    objective: get("objective"),
    operating_hours,
    catalogue: items.map(({ id }) => ({
      id,
      name: get(`${id}-name`),
      kind: get(`${id}-kind`) === "service" ? "service" : "product",
      price_paise: number(`${id}-price`, 100),
      cost_paise: get(`${id}-cost`) === "" ? null : number(`${id}-cost`, 100),
    })),
    guardrails: {
      max_discount_bps: number("discount", 100),
      min_margin_bps: number("margin", 100),
      budget_paise: number("budget", 100),
      redemption_cap: number("redemptions"),
    },
  };
}

export function ProfileForm({ initial, taxonomy }: { initial: Profile; taxonomy: Taxonomy }) {
  const [profile, setProfile] = useState(initial);
  const [items, setItems] = useState(initial.catalogue);
  const [category, setCategory] = useState(initial.category_id ?? "");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ error: boolean; text: string }>();
  const parents = new Map(taxonomy.categories.map((item) => [item.id, item.name]));
  const limits = initial.guardrails;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement | null;
    const action = button?.value ?? "save";
    const draft = readDraft(new FormData(event.currentTarget), profile.version, items);
    setBusy(true);
    setMessage(undefined);
    try {
      let saved = profile;
      if (dirty || profile.version === 0) {
        const result = await saveProfile(profile.merchant_id, draft);
        if (!result.ok) throw new Error(result.error);
        saved = result.value;
        setProfile(saved);
        setDirty(false);
      }
      if (action === "suggest") {
        const result = await suggestCategory(saved.merchant_id, saved.version);
        if (!result.ok) throw new Error(result.error);
        if (result.value.category_id) setCategory(result.value.category_id);
        setMessage({
          error: false,
          text: result.value.category_id
            ? "Review the suggested category and confirm it."
            : "The description did not point to a single category. Choose or confirm a category manually.",
        });
      } else if (action === "confirm") {
        const result = await confirmCategory(saved.merchant_id, saved.version, taxonomy.version, category);
        if (!result.ok) throw new Error(result.error);
        setProfile(result.value);
        setMessage({ error: false, text: "Business category confirmed." });
      } else {
        setMessage({ error: false, text: "Business profile saved." });
      }
    } catch (error) {
      setMessage({ error: true, text: error instanceof Error ? error.message : "The request failed." });
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="mt-6" onSubmit={submit} onChange={(event) => {
      const field: EventTarget = event.target;
      if (field instanceof HTMLSelectElement && field.name === "category") return;
      if (field instanceof HTMLTextAreaElement) setCategory("");
      setDirty(true);
    }}>
      <fieldset disabled={busy} className="grid min-w-0 gap-5">
        <section className={section}>
          <h2 className="mb-3 text-lg font-semibold">Business details</h2>
          <label className="block text-sm font-medium">
            Describe what you sell or which services you offer
            <textarea className={input} name="description" defaultValue={initial.description}
              rows={3} maxLength={2000} required />
          </label>
          <div className="mt-3 text-sm font-medium sm:max-w-sm">
            <label htmlFor="growth-objective">Growth objective</label>
            <select className={input} id="growth-objective" name="objective" defaultValue={initial.objective}>
              {Object.entries(objectiveLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </div>
        </section>

        <section className={section}>
          <h2 className="mb-3 text-lg font-semibold">Operating hours</h2>
          <p className="mb-3 text-sm text-slate-600">Local time in {initial.timezone}</p>
          {days.map((day, index) => (
            <HoursRow key={day} weekday={index} hours={initial.operating_hours.find((row) => row.weekday === index)} />
          ))}
        </section>

        <section className={section}>
          <h2 className="mb-3 text-lg font-semibold">Catalogue</h2>
          {items.map((item) => (
            <ItemRow key={item.id} item={item} remove={profile.catalogue.some(({ id }) => id === item.id)
              ? undefined : () => {
                setItems(items.filter(({ id }) => id !== item.id));
                setDirty(true);
              }} />
          ))}
          <button className={secondary} type="button"
            disabled={items.length >= 250}
            onClick={() => {
              setItems([...items, { id: crypto.randomUUID(), name: "", kind: "product", price_paise: 0, cost_paise: null }]);
              setDirty(true);
            }}>
            Add product or service
          </button>
        </section>

        <section id="offer-limits" className={section}>
          <h2 className="mb-3 text-lg font-semibold">Offer limits</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="text-sm">Maximum discount (%)<NumberInput name="discount" value={limits.max_discount_bps / 100} max={100} step={.01} /></label>
            <label className="text-sm">Minimum margin (%)<NumberInput name="margin" value={limits.min_margin_bps / 100} max={100} step={.01} /></label>
            <label className="text-sm">Campaign budget (₹)<NumberInput name="budget" value={limits.budget_paise / 100} max={20000000} step={.01} /></label>
            <label className="text-sm">Maximum redemptions<NumberInput name="redemptions" value={limits.redemption_cap} max={1000000} /></label>
          </div>
        </section>

        <section className={section}>
          <h2 className="mb-3 text-lg font-semibold">Business category</h2>
          <p className="text-sm text-slate-700">
            {profile.category_id ? `Confirmed as ${parents.get(profile.category_id) ?? profile.category_id}.` : "Awaiting your confirmation."}
          </p>
          <div className="mt-3 text-sm font-medium sm:max-w-sm">
            <label htmlFor="business-category">Category</label>
            <select className={input} id="business-category" name="category" value={category}
              aria-describedby="business-category-help"
              onChange={(event) => setCategory(event.target.value)}>
              <option value="">Select a category</option>
              {taxonomy.categories.filter((item) => item.selectable).map((item) => (
                <option key={item.id} value={item.id}>
                  {item.parent_id ? `${parents.get(item.parent_id)} / ` : ""}{item.name}
                </option>
              ))}
            </select>
            <p id="business-category-help" className="mt-1 text-sm text-slate-600">
              You can choose a category yourself. If none fits, select Other business.
            </p>
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2">
            <button className={secondary} type="submit" value="suggest">Suggest category</button>
            <button className={primary} type="submit" value="confirm" disabled={!category}>Confirm category</button>
          </div>
        </section>
        <div className="flex flex-wrap items-center gap-3">
          <button className={primary} type="submit" value="save">Save profile</button>
          {busy && <span role="status" className="text-sm">Working…</span>}
          {message && (
            <p role={message.error ? "alert" : "status"} className={message.error ? "text-sm text-red-800" : "text-sm text-emerald-900"}>
              {message.text}
            </p>
          )}
        </div>
      </fieldset>
    </form>
  );
}
