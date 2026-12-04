"use client";

import { useQuery } from "@tanstack/react-query";
import { useLocale, useTranslations } from "next-intl";
import { Badge, statusTone } from "@/components/admin/ui";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney, intlLocale, pick, relativeTime } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

interface Dashboard {
  kpi: Record<string, number>;
  listings_by_status: { status: string; n: number }[];
  listings_by_category: { path: string; name_i18n: I18nLabel; n: number }[];
  daily: { day: string; listings: number; users: number }[];
  recent_activity: { occurred_at: string; actor_kind: string; action: string; target_type: string; target_id: string | null }[];
}

const KPI_LINKS: Record<string, string> = {
  pending_review: "/admin/moderation", open_reports: "/admin/r/reports", open_cases: "/admin/r/moderation_cases",
  pending_verifications: "/admin/r/verifications", users: "/admin/r/users", listings_active: "/admin/r/listings",
  events_backlog: "/admin/r/outbox_events", open_deals: "/admin/r/deals",
};
const ATTENTION = new Set(["pending_review", "open_reports", "open_cases", "pending_verifications", "events_backlog"]);

export default function Overview() {
  const t = useTranslations("admin");
  const locale = useLocale();
  const d = useQuery({ queryKey: ["admin-dashboard"], queryFn: () => api<Dashboard>("/v1/admin/dashboard"), refetchInterval: 60_000 });
  if (!d.data) return <p className="text-ink-faint">…</p>;
  const { kpi } = d.data;
  const max = Math.max(1, ...d.data.daily.map((x) => Math.max(x.listings, x.users)));
  const nf = new Intl.NumberFormat(intlLocale(locale));

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-extrabold">{t("overview")}</h1>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {Object.entries(kpi).map(([k, v]) => {
          const hot = ATTENTION.has(k) && v > 0;
          const body = (
            <div className={`card h-full p-4 ${hot ? "ring-2 ring-sun" : ""}`}>
              <p className="text-sm text-ink-soft">{t.has(`kpi.${k}`) ? t(`kpi.${k}`) : k}</p>
              <p className="mt-1 text-3xl font-extrabold tabular-nums">
                {k === "revenue_30d_minor" ? formatMoney({ amount: v, currency: "EUR" }, locale) : nf.format(v)}
              </p>
            </div>
          );
          return KPI_LINKS[k] ? <Link key={k} href={KPI_LINKS[k]!}>{body}</Link> : <div key={k}>{body}</div>;
        })}
      </div>

      <div className="card p-5">
        <div className="mb-3 flex items-center gap-4 text-sm">
          <h2 className="me-auto font-bold">{t("daily")}</h2>
          <span className="inline-flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-sm bg-brand" />{t("kpi.listings_7d").split(" (")[0]}</span>
          <span className="inline-flex items-center gap-1.5"><i className="h-2.5 w-2.5 rounded-sm bg-sun" />{t("kpi.users_7d").split(" (")[0]}</span>
        </div>
        <svg viewBox={`0 0 ${d.data.daily.length * 20} 120`} className="h-40 w-full" preserveAspectRatio="none" role="img" aria-label={t("daily")}>
          {d.data.daily.map((x, i) => (
            <g key={x.day}>
              <title>{`${x.day}: ${x.listings} / ${x.users}`}</title>
              <rect x={i * 20 + 3} width={6} y={115 - (x.listings / max) * 110} height={(x.listings / max) * 110} rx={1.5} className="fill-brand" />
              <rect x={i * 20 + 10} width={6} y={115 - (x.users / max) * 110} height={(x.users / max) * 110} rx={1.5} className="fill-sun" />
            </g>
          ))}
          <line x1="0" x2={d.data.daily.length * 20} y1="115.5" y2="115.5" className="stroke-line" />
        </svg>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="card p-5">
          <h2 className="mb-3 font-bold">{t("byStatus")}</h2>
          <ul className="space-y-2">
            {d.data.listings_by_status.map((s) => (
              <li key={s.status} className="flex items-center justify-between">
                <Badge tone={statusTone(s.status)}>{s.status}</Badge><span className="tabular-nums">{nf.format(s.n)}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="card p-5">
          <h2 className="mb-3 font-bold">{t("byCategory")}</h2>
          <ul className="space-y-2">
            {d.data.listings_by_category.map((c) => (
              <li key={c.path} className="flex items-center justify-between gap-3 text-sm">
                <span className="truncate">{pick(c.name_i18n, locale)}</span><span className="tabular-nums text-ink-soft">{nf.format(c.n)}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="card p-5">
          <h2 className="mb-3 font-bold">{t("activity")}</h2>
          <ul className="space-y-2 text-sm">
            {d.data.recent_activity.map((a, i) => (
              <li key={i} className="flex items-baseline justify-between gap-3">
                <code className="truncate text-xs" dir="ltr">{a.action}</code>
                <span className="shrink-0 text-xs text-ink-faint">{relativeTime(a.occurred_at, locale)}</span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </div>
  );
}
