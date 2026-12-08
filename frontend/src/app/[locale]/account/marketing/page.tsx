"use client";

import { useQuery } from "@tanstack/react-query";
import { Megaphone } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { StatusBadge, type MarketingOrder } from "@/components/marketing/parts";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";

export default function MarketingOrdersPage() {
  const t = useTranslations("marketing");
  const locale = useLocale();
  const f = useFormatter();
  const rows = useQuery({ queryKey: ["mk-orders"], queryFn: () => api<MarketingOrder[]>("/v1/marketing/orders") });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("ordersTitle")}</h1>
        <Link href="/advertise" className="btn-primary"><Megaphone size={18} /> {t("browse")}</Link>
      </div>
      {rows.isLoading && <div className="skeleton h-24" />}
      {rows.data?.length === 0 && (
        <div className="panel p-10 text-center">
          <p className="text-ink-soft">{t("noOrders")}</p>
          <Link href="/advertise" className="btn-primary mt-4">{t("browse")}</Link>
        </div>
      )}
      <ul className="space-y-3">
        {rows.data?.map((o) => (
          <li key={o.id}>
            <Link href={`/account/marketing/${o.id}`} className="panel flex flex-wrap items-center gap-4 p-4 transition hover:shadow-[var(--shadow-float)]">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={o.status} />
                  <span className="text-xs text-ink-faint">{t(`kind.${o.kind}`)} · {o.public_code}</span>
                  {o.customer_unread > 0 && <span className="badge h-5 bg-cobalt px-2 text-[11px] text-on-cobalt">{t("desk.unread", { n: o.customer_unread })}</span>}
                </div>
                <p className="mt-1 truncate font-semibold">{o.placement_key ?? o.service_key ?? o.brief?.slice(0, 80)}</p>
                {o.starts_at && o.ends_at && (
                  <p className="text-sm text-ink-soft">{t("runs", { start: f.dateTime(new Date(o.starts_at), { dateStyle: "medium" }), end: f.dateTime(new Date(o.ends_at), { dateStyle: "medium" }) })}</p>
                )}
              </div>
              {o.total > 0 && <p className="font-bold tabular">{formatMoney({ amount: o.total, currency: o.currency }, locale)}</p>}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
