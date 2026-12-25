"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Globe } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { routing, usePathname, useRouter } from "@/i18n/routing";
import { api, browserCountry, setBrowserCountry } from "@/lib/api";
import { pick } from "@/lib/format";
import { usePresence } from "@/lib/motion";
import type { I18nLabel } from "@/lib/types";

interface Country { code: string; name_i18n: I18nLabel; default_currency: string }

export const LOCALE_NAMES: Record<string, string> = { sq: "Shqip", en: "English", it: "Italiano", ar: "العربية" };

export function flag(code: string): string {
  return String.fromCodePoint(...[...code.toUpperCase()].map((c) => 0x1f1a5 + c.charCodeAt(0)));
}

/** The live countries (new ones appear once the owner launches them) and the visitor's pick, from the cookie. */
export function useCountries() {
  const q = useQuery({ queryKey: ["countries"], queryFn: () => api<Country[]>("/v1/geo/countries"), staleTime: 10 * 60_000 });
  const [current, setCurrent] = useState<string | undefined>(undefined);
  useEffect(() => setCurrent(browserCountry() ?? q.data?.[0]?.code), [q.data]);
  return { countries: q.data ?? [], current, setCurrent };
}

/**
 * Country and language in one small button (a globe, the language code, and the country's flag when there is more
 * than one country), so the header stays on one line in every language. The list opens under it.
 */
export function RegionPicker() {
  const t = useTranslations("nav");
  const locale = useLocale();
  const router = useRouter();
  const pathname = usePathname();
  const qc = useQueryClient();
  const { countries, current, setCurrent } = useCountries();
  const [open, setOpen] = useState(false);
  const pres = usePresence(open);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);
  const many = countries.length > 1;

  function pickCountry(code: string) {
    setBrowserCountry(code);
    setCurrent(code);
    setOpen(false);
    void qc.invalidateQueries();
    router.refresh();
  }

  return (
    <div className="relative" ref={box}>
      <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu"
              aria-label={t("region")}
              className="inline-flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-line-strong bg-surface px-2.5 text-sm font-semibold text-ink-soft transition-colors hover:border-ink/30 hover:text-ink">
        {many && current ? <span aria-hidden className="text-base leading-none">{flag(current)}</span> : <Globe size={16} aria-hidden />}
        <span className="uppercase tracking-wide">{locale}</span>
      </button>
      {pres.mounted && (
        <div role="menu" data-state={pres.state}
             className="motion-pop absolute end-0 top-11 z-40 w-64 rounded-[var(--radius-card)] bg-raised p-2 shadow-[var(--shadow-float)] ring-1 ring-line">
          <div role="group" aria-label={t("language")}>
            <p className="px-2 pb-1 pt-1.5 text-xs font-semibold text-ink-faint">{t("language")}</p>
            {routing.locales.map((l) => (
              <button key={l} type="button" role="menuitemradio" aria-checked={l === locale} lang={l}
                      onClick={() => { setOpen(false); router.replace(pathname, { locale: l }); }}
                      className={`flex w-full items-center gap-3 rounded-[var(--radius-control)] px-2 py-2 text-start text-sm transition-colors hover:bg-ink/5 ${l === locale ? "bg-ink/5 font-semibold" : ""}`}>
                <span className="w-7 text-xs font-bold uppercase text-ink-faint">{l}</span>
                <span className="min-w-0 flex-1 truncate">{LOCALE_NAMES[l]}</span>
                {l === locale && <Check size={16} className="text-cobalt" />}
              </button>
            ))}
          </div>
          {many && (
            <div role="group" aria-label={t("country")} className="mt-1 border-t border-line pt-1">
              <p className="px-2 pb-1 pt-1.5 text-xs font-semibold text-ink-faint">{t("country")}</p>
              {countries.map((c) => (
                <button key={c.code} type="button" role="menuitemradio" aria-checked={c.code === current}
                        onClick={() => pickCountry(c.code)}
                        className={`flex w-full items-center gap-3 rounded-[var(--radius-control)] px-2 py-2 text-start text-sm transition-colors hover:bg-ink/5 ${c.code === current ? "bg-ink/5 font-semibold" : ""}`}>
                  <span aria-hidden className="w-7 text-base leading-none">{flag(c.code)}</span>
                  <span className="min-w-0 flex-1 truncate">{pick(c.name_i18n, locale)}</span>
                  <span className="text-xs text-ink-faint">{c.default_currency}</span>
                  {c.code === current && <Check size={16} className="text-cobalt" />}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
