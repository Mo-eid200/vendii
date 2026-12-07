"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Info, TrendingDown, TrendingUp } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { PriceInsight } from "@/lib/types";

/**
 * Usual price range for this type, deal and area (from comparable live listings), with a gentle signal on
 * where the seller's price sits. A suggestion only: nothing is blocked.
 */
export function PriceRange({ categoryId, tx, locationId, attributes, priceMinor, currency }: {
  categoryId: string; tx: string; locationId: string | null; attributes: Record<string, unknown>;
  priceMinor: number | null; currency: string;
}) {
  const t = useTranslations("sell.range");
  const locale = useLocale();
  const area = typeof attributes.area_m2 === "number" ? attributes.area_m2 : null;
  const q = useQuery({
    queryKey: ["price-estimate", categoryId, tx, locationId, area, priceMinor, currency],
    queryFn: () => api<{ insight: PriceInsight | null }>("/v1/listings/price-estimate", {
      method: "POST",
      body: { category_id: categoryId, transaction_type: tx, location_id: locationId, attributes, price_amount: priceMinor, price_currency: currency },
    }).then((r) => r.insight),
    enabled: Boolean(locationId),
    staleTime: 5 * 60_000,
  });
  if (!locationId) return null;
  if (q.isLoading) return <div className="skeleton h-24" />;
  const i = q.data;
  if (!i) {
    return (
      <p className="flex items-start gap-2 rounded-[var(--radius-control)] bg-canvas p-4 text-sm text-ink-soft">
        <Info size={16} className="mt-0.5 shrink-0" /> {t("none")}
      </p>
    );
  }
  const money = (v: number) => formatMoney({ amount: v, currency: i.currency }, locale) ?? "";
  const perM2 = i.basis === "per_m2";
  const low = i.estimate?.low ?? i.p25;
  const high = i.estimate?.high ?? i.p75;
  const tone = i.position === "low" ? "text-trust" : i.position === "high" ? "text-danger" : "text-trust";
  const Icon = i.position === "high" ? TrendingUp : i.position === "low" ? TrendingDown : CheckCircle2;
  return (
    <section className="rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5" aria-label={t("title")}>
      <p className="text-sm font-semibold text-ink-soft">{t("title")}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">
        {money(low)} <span className="text-ink-faint">–</span> {money(high)}
      </p>
      {perM2 && !i.estimate && <p className="text-sm text-ink-soft">{t("perM2")}</p>}
      <p className="mt-1 text-xs text-ink-faint">{t("basedOn", { count: i.count })}</p>
      {i.position && (
        <p className={`mt-3 flex items-center gap-2 text-sm font-semibold ${tone}`}>
          <Icon size={17} /> {t(`position.${i.position}`)}
        </p>
      )}
    </section>
  );
}
