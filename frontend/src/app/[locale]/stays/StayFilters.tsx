"use client";

import { SlidersHorizontal, Star, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, useTransition } from "react";
import { useRouter } from "@/i18n/routing";
import { FILTER_AMENITIES, PROPERTY_TYPES, SCORES, STAY_FILTER_KEYS, STAY_OPTIONS, STAY_SORTS, toggleIn } from "@/lib/stays";

const KEEP = new Set(["location", "check_in", "check_out", "adults", "children", "rooms", "view", "bbox", "sort"]);

/**
 * The Stays filters: what kind of place, stars, the most for the whole stay, guest score, the terms guests weigh
 * (free cancellation, breakfast, pay at the property, instant confirmation) and facilities. Every change reloads the
 * results at once; the address carries them.
 */
export function StayFilters({ query, currency, nights }: { query: Record<string, string>; currency: string; nights: number }) {
  const t = useTranslations("stays");
  const locale = useLocale();
  const router = useRouter();
  const [pending, start] = useTransition();
  const [price, setPrice] = useState(query.price_max ?? "");
  useEffect(() => setPrice(query.price_max ?? ""), [query.price_max]);

  function go(patch: Record<string, string | null>) {
    const next: Record<string, string> = {};
    for (const [k, v] of Object.entries(query)) if (k !== "page") next[k] = v;
    for (const [k, v] of Object.entries(patch)) { if (v) next[k] = v; else delete next[k]; }
    start(() => router.push({ pathname: "/stays", query: next }, { scroll: false }));
  }
  const active = STAY_FILTER_KEYS.filter((k) => k !== "location" && query[k]).length;
  const on = (k: string, v: string) => (query[k] ?? "").split(",").includes(v);
  const chip = (selected: boolean) => `chip h-9 ${selected ? "chip-on" : ""}`;
  const group = "border-t border-line pt-5";
  const head = "mb-3 text-sm font-bold";

  return (
    <div className={`panel space-y-5 p-5 transition-opacity ${pending ? "opacity-60" : ""}`} aria-busy={pending}>
      <div className="flex items-center gap-2">
        <SlidersHorizontal size={18} aria-hidden />
        <h2 className="me-auto text-lg font-bold">{t("filters.title")}</h2>
        {active > 0 && (
          <button type="button" className="btn-ghost h-8 px-2 text-sm"
                  onClick={() => go(Object.fromEntries(Object.keys(query).filter((k) => !KEEP.has(k)).map((k) => [k, null])))}>
            <X size={14} aria-hidden /> {t("filters.clear", { n: active })}
          </button>
        )}
      </div>

      <fieldset>
        <legend className={head}>{t("filters.priceMax", { n: nights })}</legend>
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); go({ price_max: price && Number(price) > 0 ? String(Math.round(Number(price))) : null, currency: price ? currency : null }); }}>
          <div className="relative flex-1">
            <input type="number" inputMode="numeric" min={1} step={1} className="field pe-12 tabular" value={price}
                   onChange={(e) => setPrice(e.target.value)} placeholder={t("filters.noLimit")} aria-label={t("filters.priceMax", { n: nights })} />
            <span className="pointer-events-none absolute inset-y-0 end-3 flex items-center text-sm text-ink-soft">{currencySymbol(currency, locale)}</span>
          </div>
          <button type="submit" className="btn-ghost h-11 px-3 text-sm">{t("filters.apply")}</button>
        </form>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("filters.options")}</legend>
        <div className="space-y-2.5">
          {STAY_OPTIONS.map((k) => (
            <label key={k} className="flex cursor-pointer items-start gap-3 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-book" checked={query[k] === "true"}
                     onChange={(e) => go({ [k]: e.target.checked ? "true" : null })} />
              <span><span className="font-medium">{t(`filters.option.${k}`)}</span>
                <span className="block text-xs text-ink-soft">{t(`filters.optionHint.${k}`)}</span></span>
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("filters.type")}</legend>
        <div className="flex flex-wrap gap-2">
          {PROPERTY_TYPES.filter((k) => k !== "other").map((k) => (
            <button key={k} type="button" className={chip(on("type", k))} aria-pressed={on("type", k)}
                    onClick={() => go({ type: toggleIn(query.type, k) })}>{t(`type.${k}`)}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("filters.score")}</legend>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={chip(!query.score_min)} aria-pressed={!query.score_min} onClick={() => go({ score_min: null })}>{t("filters.any")}</button>
          {SCORES.map((s) => (
            <button key={s} type="button" className={`${chip(query.score_min === s)} tabular`} aria-pressed={query.score_min === s}
                    onClick={() => go({ score_min: query.score_min === s ? null : s })}>{t("filters.scoreMin", { n: s })}</button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("filters.stars")}</legend>
        <div className="flex flex-wrap gap-2">
          {["5", "4", "3", "2", "1"].map((s) => (
            <button key={s} type="button" className={`${chip(on("stars", s))} tabular`} aria-pressed={on("stars", s)}
                    aria-label={t("starsN", { n: Number(s) })} onClick={() => go({ stars: toggleIn(query.stars, s) })}>
              {s} <Star size={13} className="fill-signal text-signal" aria-hidden />
            </button>
          ))}
        </div>
      </fieldset>

      <fieldset className={group}>
        <legend className={head}>{t("filters.amenities")}</legend>
        <div className="flex flex-wrap gap-2">
          {FILTER_AMENITIES.map((k) => (
            <button key={k} type="button" className={chip(on("amenities", k))} aria-pressed={on("amenities", k)}
                    onClick={() => go({ amenities: toggleIn(query.amenities, k) })}>{t(`amenity.${k}`)}</button>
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
export function StaySort({ query }: { query: Record<string, string> }) {
  const t = useTranslations("stays");
  const router = useRouter();
  return (
    <label className="flex items-center gap-2 text-sm">
      <span className="whitespace-nowrap text-ink-soft">{t("sortBy")}</span>
      <select className="field h-9 w-auto py-0 text-sm" value={query.sort ?? "recommended"}
              onChange={(e) => {
                const rest = Object.fromEntries(Object.entries(query).filter(([k]) => k !== "page" && k !== "sort"));
                router.push({ pathname: "/stays", query: e.target.value === "recommended" ? rest : { ...rest, sort: e.target.value } }, { scroll: false });
              }}>
        {STAY_SORTS.map((s) => <option key={s} value={s}>{t(`sort.${s}`)}</option>)}
      </select>
    </label>
  );
}
