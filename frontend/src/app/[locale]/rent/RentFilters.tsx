"use client";

import { SlidersHorizontal, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { useRouter } from "@/i18n/routing";
import {
  omit, RENT_BODIES, RENT_FILTER_KEYS, RENT_FUELS, RENT_OPTIONS, RENT_SEATS, RENT_TRANSMISSIONS, RENT_TYPES, toggleIn,
} from "@/lib/rentQuery";

/**
 * The rental filters: kind of vehicle, gearbox, seats, fuel, body, price a day, and the owner's terms renters care
 * about (instant booking, free cancellation, unlimited km, delivery, one-way, card or cash). Every change reloads the
 * results right away; the address carries the filters.
 */
export function RentFilters({ query, currency }: { query: Record<string, string>; currency: string }) {
  const t = useTranslations("carRental");
  const locale = useLocale();
  const router = useRouter();
  const [pending, start] = useTransition();
  const [price, setPrice] = useState(query.price_max ?? "");
  useEffect(() => setPrice(query.price_max ?? ""), [query.price_max]);

  function go(patch: Record<string, string | null>) {
    const next: Record<string, string> = {};
    for (const [k, v] of Object.entries(query)) if (k !== "page") next[k] = v;
    for (const [k, v] of Object.entries(patch)) { if (v) next[k] = v; else delete next[k]; }
    start(() => router.push({ pathname: "/rent", query: next }, { scroll: false }));
  }
  const active = RENT_FILTER_KEYS.filter((k) => k !== "location" && query[k]).length;
  const on = (k: string, v: string) => (query[k] ?? "").split(",").includes(v);

  const chip = (selected: boolean) => `chip h-9 ${selected ? "chip-on" : ""}`;
  const group = "border-t border-line pt-5";
  const head = "mb-3 text-sm font-bold";

  return (
    <div className={`panel space-y-5 p-5 transition-opacity ${pending ? "opacity-60" : ""}`} aria-busy={pending}>
      <div className="flex items-center gap-2">
        <SlidersHorizontal size={18} aria-hidden />
        <h2 className="me-auto text-lg font-bold">{t("section.filters")}</h2>
        {active > 0 && (
          <button type="button" className="btn-ghost h-8 px-2 text-sm"
                  onClick={() => go(Object.fromEntries(RENT_FILTER_KEYS.filter((k) => k !== "location").map((k) => [k, null])))}>
            <X size={14} aria-hidden /> {t("section.clear", { n: active })}
          </button>
        )}
      </div>

      <fieldset>
        <legend className={head}>{t("section.type")}</legend>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={chip(!query.category)} aria-pressed={!query.category} onClick={() => go({ category: null })}>{t("section.anyType")}</button>
          {RENT_TYPES.map((k) => {
            const v = `vehicles.${k}`;
            return <button key={k} type="button" className={chip(query.category === v)} aria-pressed={query.category === v}
                           onClick={() => go({ category: query.category === v ? null : v })}>{t(`section.types.${k}`)}</button>;
          })}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.transmission")}</legend>
        <div className="grid grid-cols-2 gap-2">
          {RENT_TRANSMISSIONS.map((k) => (
            <button key={k} type="button" className={`${chip(on("transmission", k))} justify-center`} aria-pressed={on("transmission", k)}
                    onClick={() => go({ transmission: toggleIn(query.transmission, k) })}>{t(`section.spec.${k}`)}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.seats")}</legend>
        <div className="flex flex-wrap gap-2">
          {RENT_SEATS.map((n) => (
            <button key={n} type="button" className={`${chip(query.seats === n)} min-w-12 justify-center tabular`} aria-pressed={query.seats === n}
                    onClick={() => go({ seats: query.seats === n ? null : n })}>{n}+</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.priceMax")}</legend>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); go({ price_max: price && Number(price) > 0 ? String(Math.round(Number(price))) : null, currency: price ? currency : null }); }}>
          <div className="relative flex-1">
            <input type="number" inputMode="numeric" min={1} step={1} className="field pe-20 tabular" value={price}
                   onChange={(e) => setPrice(e.target.value)} placeholder={t("section.noLimit")} aria-label={t("section.priceMax")} />
            <span className="pointer-events-none absolute inset-y-0 end-3 flex items-center text-sm text-ink-soft">{currencySymbol(currency, locale)} {t("perDay")}</span>
          </div>
          <button type="submit" className="btn-ghost h-11 px-3 text-sm">{t("section.apply")}</button>
        </form>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.options")}</legend>
        <div className="space-y-2.5">
          {RENT_OPTIONS.map((k) => (
            <label key={k} className="flex cursor-pointer items-start gap-3 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-book" checked={query[k] === "true"}
                     onChange={(e) => go({ [k]: e.target.checked ? "true" : null })} />
              <span><span className="font-medium">{t(`section.option.${k}`)}</span>
                <span className="block text-xs text-ink-soft">{t(`section.optionHint.${k}`)}</span></span>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.driver")}</legend>
        <div className="flex flex-wrap gap-2">
          {([["", "section.driverAny"], ["true", "withDriver"], ["false", "section.selfDrive"]] as const).map(([v, label]) => (
            <button key={label} type="button" className={chip((query.driver ?? "") === v)} aria-pressed={(query.driver ?? "") === v}
                    onClick={() => go({ driver: v || null })}>{t(label)}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("payWith")}</legend>
        <div className="flex flex-wrap gap-2">
          {([["", "section.driverAny"], ["card", "pay.card"], ["cash", "pay.cash"]] as const).map(([v, label]) => (
            <button key={label} type="button" className={chip((query.pay ?? "") === v)} aria-pressed={(query.pay ?? "") === v}
                    onClick={() => go({ pay: v || null })}>{t(label)}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("fuel")}</legend>
        <div className="flex flex-wrap gap-2">
          {RENT_FUELS.map((k) => (
            <button key={k} type="button" className={chip(on("fuel", k))} aria-pressed={on("fuel", k)}
                    onClick={() => go({ fuel: toggleIn(query.fuel, k) })}>{t(`section.fuel.${k}`)}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("section.body")}</legend>
        <div className="flex flex-wrap gap-2">
          {RENT_BODIES.map((k) => (
            <button key={k} type="button" className={chip(on("body", k))} aria-pressed={on("body", k)}
                    onClick={() => go({ body: toggleIn(query.body, k) })}>{t(`section.bodies.${k}`)}</button>
          ))}
        </div>
      </fieldset>
    </div>
  );
}

/** "€", "L", "$": the short sign of a currency in the reader's language, or its code. */
function currencySymbol(currency: string, locale: string): string {
  try {
    return new Intl.NumberFormat(locale, { style: "currency", currency, currencyDisplay: "narrowSymbol" })
      .formatToParts(0).find((p) => p.type === "currency")?.value ?? currency;
  } catch {
    return currency;
  }
}

/** Sort order, beside the result count. */
export function RentSort({ query }: { query: Record<string, string> }) {
  const t = useTranslations("carRental");
  const router = useRouter();
  const sorts = ["recommended", "price_asc", "price_desc", "rating", "newest"] as const;
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="text-ink-soft">{t("section.sortBy")}</span>
      <select className="field h-9 w-auto py-0 text-sm" value={query.sort ?? "recommended"}
              onChange={(e) => {
                const rest = omit(query, "page", "sort");
                router.push({ pathname: "/rent", query: e.target.value === "recommended" ? rest : { ...rest, sort: e.target.value } }, { scroll: false });
              }}>
        {sorts.map((s) => <option key={s} value={s}>{t(`section.sort.${s}`)}</option>)}
      </select>
    </label>
  );
}
