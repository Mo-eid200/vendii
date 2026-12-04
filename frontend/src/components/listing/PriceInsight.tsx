"use client";

import { useQuery } from "@tanstack/react-query";
import { TrendingDown, TrendingUp } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { PriceInsight as Insight } from "@/lib/types";

/** Where this price sits among comparable live listings (same category, area, size or make/model/year). */
export function PriceInsight({ listingId, initial }: { listingId: string; initial?: Insight | null }) {
  const t = useTranslations("insight");
  const locale = useLocale();
  const q = useQuery({
    queryKey: ["price-insight", listingId],
    queryFn: () => api<{ insight: Insight | null }>(`/v1/listings/${listingId}/price-insight`).then((r) => r.insight),
    initialData: initial,
    staleTime: 10 * 60_000,
  });
  const i = q.data;
  if (!i || !i.position) return null;
  const money = (v: number) => formatMoney({ amount: v, currency: i.currency }, locale);
  const lo = i.p25 * 0.8;
  const hi = i.p75 * 1.2;
  const pct = (v: number) => Math.min(100, Math.max(0, ((v - lo) / (hi - lo)) * 100));
  const mine = i.median * (1 + (i.difference_pct ?? 0) / 100);
  const tone = i.position === "low" ? "text-trust" : i.position === "high" ? "text-danger" : "text-ink";
  return (
    <section className="panel p-5" aria-labelledby="insight-title">
      <div className="flex items-start gap-3">
        <div className="me-auto">
          <h2 id="insight-title" className="text-lg font-bold">{t("title")}</h2>
          <p className="text-sm text-ink-soft">{t("basedOn", { count: i.count })}</p>
        </div>
        <span className={`inline-flex items-center gap-1 font-semibold ${tone}`}>
          {i.position === "low" ? <TrendingDown size={18} /> : i.position === "high" ? <TrendingUp size={18} /> : null}
          {t(`position.${i.position}`)}
        </span>
      </div>
      <div className="relative mt-6 h-2 rounded-full bg-line" aria-hidden>
        <div className="absolute inset-y-0 rounded-full bg-trust/35" style={{ insetInlineStart: `${pct(i.p25)}%`, insetInlineEnd: `${100 - pct(i.p75)}%` }} />
        <div className="absolute -top-1.5 h-5 w-5 -translate-x-1/2 rounded-full border-[3px] border-white bg-ink shadow rtl:translate-x-1/2"
             style={{ insetInlineStart: `${pct(mine)}%` }} />
      </div>
      <div className="mt-3 flex justify-between text-[13px] text-ink-soft tabular">
        <span>{money(i.p25)}{i.basis === "per_m2" ? " /m²" : ""}</span>
        <span className="font-semibold text-ink">{t("typical")} {money(i.median)}{i.basis === "per_m2" ? " /m²" : ""}</span>
        <span>{money(i.p75)}{i.basis === "per_m2" ? " /m²" : ""}</span>
      </div>
      {i.difference_pct != null && i.difference_pct !== 0 && (
        <p className="mt-3 text-sm text-ink-soft">{t(i.difference_pct > 0 ? "above" : "below", { pct: Math.abs(i.difference_pct) })}</p>
      )}
    </section>
  );
}
