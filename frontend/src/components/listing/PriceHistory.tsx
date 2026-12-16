import { History, TrendingDown, TrendingUp } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { formatMoney, intlLocale } from "@/lib/format";
import { daysBetween } from "@/lib/realEstate";
import type { PriceHistory as History_ } from "@/lib/types";

/** When it was listed, at what price, every change since, and how long it has been on the site. */
export async function PriceHistory({ history, locale, now }: { history: History_; locale: string; now: number }) {
  const t = await getTranslations("listing");
  const date = (iso: string) => new Intl.DateTimeFormat(intlLocale(locale), { day: "numeric", month: "short", year: "numeric" })
    .format(new Date(iso));
  const money = (v: number | null) => (v == null ? t("priceOnRequest") : formatMoney({ amount: v, currency: history.currency }, locale));
  const days = daysBetween(history.listed.at, now);
  const rows = [...history.changes].reverse();   // newest first
  return (
    <section aria-labelledby="price-history" className="panel p-5">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <h2 id="price-history" className="me-auto inline-flex items-center gap-2 text-lg font-bold"><History size={18} aria-hidden /> {t("priceHistory")}</h2>
        <p className="text-sm text-ink-soft">{t("daysOnSite", { count: days })}</p>
      </div>
      <ol className="mt-4 divide-y divide-line text-[15px]">
        {rows.map((c, i) => (
          <li key={i} className="flex items-center gap-3 py-2.5">
            <span className="w-28 shrink-0 text-sm text-ink-soft">{date(c.at)}</span>
            <span className="me-auto">{t("priceChanged")}</span>
            {c.change_pct != null && (
              <span className={`inline-flex items-center gap-1 text-sm font-semibold ${c.change_pct < 0 ? "text-trust" : "text-danger"}`}>
                {c.change_pct < 0 ? <TrendingDown size={14} aria-hidden /> : <TrendingUp size={14} aria-hidden />}
                {c.change_pct > 0 ? "+" : ""}{new Intl.NumberFormat(intlLocale(locale), { maximumFractionDigits: 1 }).format(c.change_pct)}%
              </span>
            )}
            <span className="w-32 text-end font-semibold tabular">{money(c.to)}</span>
          </li>
        ))}
        <li className="flex items-center gap-3 py-2.5">
          <span className="w-28 shrink-0 text-sm text-ink-soft">{date(history.listed.at)}</span>
          <span className="me-auto">{t("listedAt")}</span>
          <span className="w-32 text-end font-semibold tabular">{money(history.listed.amount)}</span>
        </li>
      </ol>
    </section>
  );
}
