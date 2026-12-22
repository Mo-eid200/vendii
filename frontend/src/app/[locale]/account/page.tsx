"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronRight, Eye, Heart, MessageCircle, Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";
import { CompanyGuide } from "@/components/account/CompanyGuide";
import { CompanySetup } from "@/components/account/CompanySetup";
import { ViewsChart } from "@/components/account/ViewsChart";
import { TrustBadges, TrustScore } from "@/components/TrustBadges";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { MyProfile } from "@/lib/types";
import { useWorkspace } from "@/lib/workspace";

interface Overview {
  totals: { active: number; drafts: number; in_review: number; views: number; saves: number; conversations: number };
  views_30d: { day: string; views: number }[];
  attention: { id: string; public_code: string; title: string; status: string; reason: string; quality_score: number | null }[];
  unanswered: number;
  verification: { email: string | null; email_verified: boolean; phone: string | null; phone_verified: boolean; mfa_enabled: boolean };
  trust: { score: number | null; badges: string[] };
}

export default function AccountOverview() {
  const t = useTranslations("account");
  const ws = useWorkspace();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Overview>("/v1/me/dashboard") });
  const prof = useQuery({ queryKey: ["my-profile"], queryFn: () => api<MyProfile>("/v1/me/profile") });
  const d = q.data;
  if (!d) return <div className="space-y-4"><div className="skeleton h-28" /><div className="skeleton h-56" /></div>;

  const kpis = [
    { label: t("kpi.active"), value: d.totals.active, icon: null },
    { label: t("kpi.views"), value: d.totals.views, icon: <Eye size={16} /> },
    { label: t("kpi.saves"), value: d.totals.saves, icon: <Heart size={16} /> },
    { label: t("kpi.chats"), value: d.totals.conversations, icon: <MessageCircle size={16} /> },
  ];
  const c = prof.data?.completeness;
  return (
    <div className="space-y-6">
      <h1 className="text-[30px] font-bold">
        {ws.business ? t("helloCompany", { name: ws.business.display_name }) : t("hello")}
      </h1>

      {ws.mode === "business" && <CompanySetup />}
      {ws.mode === "business" && <CompanyGuide />}

      {d.unanswered > 0 && (
        <Link href="/inbox" className="flex items-center gap-3 rounded-[var(--radius-card)] bg-cobalt p-4 font-semibold text-on-cobalt">
          <MessageCircle size={20} /> {t("unanswered", { count: d.unanswered })}
          <ChevronRight size={18} className="ms-auto rtl:rotate-180" />
        </Link>
      )}

      <dl className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {kpis.map((k) => (
          <div key={k.label} className="panel p-4">
            <dt className="flex items-center gap-1.5 text-sm text-ink-soft">{k.icon}{k.label}</dt>
            <dd className="mt-1 display text-[28px] font-bold tabular">{k.value.toLocaleString()}</dd>
          </div>
        ))}
      </dl>

      <ViewsChart data={d.views_30d.map((r) => ({ day: r.day, views: Number(r.views) }))} title={t("views30")} />

      <div className="grid gap-4 lg:grid-cols-2">
        <section className="panel p-5">
          <h2 className="text-lg font-bold">{t("attention")}</h2>
          {d.attention.length ? (
            <ul className="mt-3 divide-y divide-line">
              {d.attention.map((a) => (
                <li key={a.id}>
                  <Link href={{ pathname: "/account/listings", query: { open: a.id } }} className="flex items-center gap-3 py-3">
                    <AlertTriangle size={18} className={a.reason === "rejected" ? "text-danger" : "text-ink-soft"} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium">{a.title || t("untitled")}</span>
                      <span className="text-sm text-ink-soft">{t(`reason.${a.reason}`)}</span>
                    </span>
                    <ChevronRight size={18} className="text-ink-faint rtl:rotate-180" />
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="mt-3 text-ink-soft">{t("allGood")}</p>
          )}
        </section>

        <section className="panel space-y-4 p-5">
          <h2 className="text-lg font-bold">{t("trustTitle")}</h2>
          <TrustScore score={d.trust.score} />
          <TrustBadges badges={d.trust.badges} max={8} />
          {c && c.percent < 100 && (
            <div>
              <div className="flex items-baseline justify-between text-sm">
                <span className="font-semibold">{t("profileComplete", { pct: c.percent })}</span>
                <Link href="/account/profile" className="font-semibold text-cobalt">{t("finishProfile")}</Link>
              </div>
              <div className="mt-2 h-2 overflow-hidden rounded-full bg-line"><div className="h-full rounded-full bg-cobalt" style={{ width: `${c.percent}%` }} /></div>
              <ul className="mt-3 flex flex-wrap gap-1.5">
                {c.missing.slice(0, 4).map((m) => <li key={m} className="badge-quiet">{t(`missing.${m}`)}</li>)}
              </ul>
            </div>
          )}
          {(!d.verification.phone_verified || !d.verification.email_verified) && (
            <Link href="/account/verification" className="btn-outline w-full"><Sparkles size={16} /> {t("verifyCta")}</Link>
          )}
        </section>
      </div>
    </div>
  );
}
