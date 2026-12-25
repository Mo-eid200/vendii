import { getRequestConfig } from "next-intl/server";
import { hasLocale } from "next-intl";
import { API_URL, serverCountry } from "@/lib/api";
import { routing } from "./routing";

export default getRequestConfig(async ({ requestLocale }) => {
  const requested = await requestLocale;
  const locale = hasLocale(routing.locales, requested) ? requested : routing.defaultLocale;
  // Missing keys fall back to English so a partly translated locale never shows raw keys.
  const [own, en, overrides, timeZone] = await Promise.all([
    import(`../../messages/${locale}.json`).then((m) => m.default),
    import("../../messages/en.json").then((m) => m.default),
    dashboardOverrides(locale),
    countryTimeZone(),
  ]);
  return { locale, messages: deepMerge(deepMerge(en, own), overrides), timeZone };
});

const FALLBACK_ZONE = "Europe/Tirane";

/** Dates and times on the page show in the chosen country's own time zone (cached an hour per country). */
async function countryTimeZone(): Promise<string> {
  const country = await serverCountry(); // nothing at build time: the default country's zone
  try {
    const res = await fetch(`${API_URL}/v1/geo/country${country ? `?country=${country}` : ""}`,
      { next: { revalidate: 3600 }, signal: AbortSignal.timeout(1500) });
    if (!res.ok) return FALLBACK_ZONE;
    const tz = ((await res.json()) as { timezone?: string }).timezone;
    return tz && isZone(tz) ? tz : FALLBACK_ZONE;
  } catch {
    return FALLBACK_ZONE;
  }
}

function isZone(tz: string): boolean {
  try {
    new Intl.DateTimeFormat("en", { timeZone: tz });
    return true;
  } catch {
    return false;
  }
}

/** Texts edited in Dashboard → Languages & text → Site texts. Cached 60 s; the site never breaks if the API is down. */
async function dashboardOverrides(locale: string): Promise<Json> {
  const base = process.env.API_INTERNAL_URL ?? process.env.NEXT_PUBLIC_API_URL ?? "";
  try {
    const res = await fetch(`${base}/v1/i18n/${locale}/strings`, { next: { revalidate: 60 } });
    if (!res.ok) return {};
    const flat = (await res.json()) as Record<string, Record<string, string>>;
    const out: Json = {};
    for (const [ns, entries] of Object.entries(flat)) {
      for (const [key, value] of Object.entries(entries)) {
        // "sort.newest" under "search" → { search: { sort: { newest } } }
        let node = (out[ns] ??= {}) as Json;
        const parts = key.split(".");
        parts.slice(0, -1).forEach((p) => { node = (typeof node[p] === "object" ? node[p] : (node[p] = {})) as Json; });
        node[parts.at(-1)!] = value;
      }
    }
    return out;
  } catch {
    return {};
  }
}

type Json = { [k: string]: string | Json };
function deepMerge(base: Json, over: Json): Json {
  const out: Json = { ...base };
  for (const [k, v] of Object.entries(over)) {
    const b = out[k];
    out[k] = typeof v === "object" && typeof b === "object" ? deepMerge(b, v) : v;
  }
  return out;
}
