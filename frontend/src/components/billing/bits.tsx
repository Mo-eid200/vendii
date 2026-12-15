"use client";

import { Bot, Check, Gauge, Images, Languages, UsersRound } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import type { ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { ApiError } from "@/lib/api";
import { formatMoney, intlLocale } from "@/lib/format";
import type { Meter as MeterT, Metric, Plan } from "@/lib/types";

export function isQuota(e: unknown): e is ApiError {
  return e instanceof ApiError && e.status === 402;
}

/** One plan: price, what a month includes, and an action (a link on the price page, a button in the account). */
export function PlanCard({ plan, current, action }: { plan: Plan; current?: boolean; action?: ReactNode }) {
  const t = useTranslations("billing");
  const locale = useLocale();
  const n = (v: number | null) => (v == null ? null : new Intl.NumberFormat(intlLocale(locale)).format(v));
  const price = plan.price_amount > 0 ? formatMoney({ amount: plan.price_amount, currency: plan.currency }, locale) : null;
  return (
    <article className={`card flex flex-col gap-4 p-5 sm:p-6 ${current ? "ring-2 ring-cobalt" : ""}`} aria-current={current ? "true" : undefined}>
      <header>
        <div className="flex items-center gap-2">
          <h3 className="text-lg font-bold">{plan.name}</h3>
          {current && <span className="chip h-6 border-transparent bg-cobalt px-2 text-xs text-on-cobalt">{t("current")}</span>}
        </div>
        <p className="mt-2 flex items-baseline gap-1.5">
          <span className="text-[32px] font-bold leading-none tabular">{price ?? t("free")}</span>
          {price && <span className="text-sm text-ink-soft">{t("perMonth")}</span>}
        </p>
        {price && plan.vat ? <p className="mt-1 text-xs text-ink-faint">{t("inclVat")}</p> : null}
        {plan.description && <p className="mt-2 text-sm text-ink-soft">{plan.description}</p>}
      </header>
      <ul className="space-y-2 text-sm">
        <li className="flex gap-2.5"><Bot size={17} className="mt-0.5 shrink-0 text-cobalt" />
          {plan.agent_negotiations == null ? t("negotiationsUnlimited") : t("negotiations", { n: n(plan.agent_negotiations) ?? "0", count: plan.agent_negotiations })}
        </li>
        <li className="flex gap-2.5"><Images size={17} className="mt-0.5 shrink-0 text-cobalt" />
          {plan.photos_per_listing == null ? t("photosUnlimited") : t("photos", { n: plan.photos_per_listing })}
        </li>
        <li className="flex gap-2.5"><Languages size={17} className="mt-0.5 shrink-0 text-cobalt" />
          {plan.ai_credits == null ? t("creditsUnlimited") : t("credits", { n: n(plan.ai_credits) ?? "0" })}
        </li>
        {plan.audience === "organization" && (
          <li className={`flex gap-2.5 ${plan.workspace ? "" : "text-ink-faint line-through"}`}>
            <UsersRound size={17} className={`mt-0.5 shrink-0 ${plan.workspace ? "text-cobalt" : ""}`} />
            {t.has(`workspacePlan.${plan.workspace_plan}`) ? t(`workspacePlan.${plan.workspace_plan}`) : t("workspace")}
          </li>
        )}
        <li className="flex gap-2.5"><Check size={17} className="mt-0.5 shrink-0 text-trust" /> {t("always")}</li>
      </ul>
      {action && <div className="mt-auto pt-1">{action}</div>}
    </article>
  );
}

/** Used / allowed this month. A bar plus the numbers in words, so the bar is never the only signal. */
export function Meter({ metric, m }: { metric: Metric; m: MeterT }) {
  const t = useTranslations("billing");
  const locale = useLocale();
  const fmt = (v: number) => new Intl.NumberFormat(intlLocale(locale)).format(v);
  const pct = m.limit ? Math.min(100, Math.round((m.used / m.limit) * 100)) : 0;
  const out = m.limit != null && m.used >= m.limit;
  const low = !out && m.limit != null && pct >= 80;
  const Icon = metric === "agent_negotiations" ? Bot : Languages;
  return (
    <div className="panel space-y-3 p-4">
      <div className="flex items-center gap-2">
        <Icon size={18} className="text-cobalt" />
        <p className="me-auto font-semibold">{t(`metric.${metric}`)}</p>
        {out && <span className="chip h-6 border-transparent bg-danger-tint px-2 text-xs text-danger">{t("usedUp")}</span>}
        {low && <span className="chip h-6 border-transparent bg-signal-tint px-2 text-xs">{t("almostUsed")}</span>}
      </div>
      {m.limit == null ? (
        <p className="text-sm text-ink-soft"><b className="tabular text-ink">{fmt(m.used)}</b> {t("usedNoLimit")}</p>
      ) : (
        <>
          <div className="h-2 overflow-hidden rounded-full bg-line" role="meter" aria-valuemin={0} aria-valuemax={m.limit} aria-valuenow={m.used}
               aria-label={t(`metric.${metric}`)}>
            <div className={`h-full rounded-full transition-[width] duration-[var(--d-slow)] ease-[var(--ease-out)] ${out ? "bg-danger" : low ? "bg-signal" : "bg-cobalt"}`}
                 style={{ width: `${Math.max(pct, m.used > 0 ? 3 : 0)}%` }} />
          </div>
          <p className="text-sm text-ink-soft">{t("usedOf", { used: fmt(m.used), limit: fmt(m.limit) })}</p>
        </>
      )}
    </div>
  );
}

/** Shown when the plan's allowance ran out (HTTP 402): what happened and where to get more. */
export function QuotaNotice({ error }: { error: ApiError }) {
  const t = useTranslations("billing");
  const d = (error.problem.details ?? {}) as { metric?: string; feature?: string; limit?: number };
  const key = d.feature === "workspace" ? "workspace" : d.metric === "ai_credits" ? "ai_credits" : "agent_negotiations";
  return (
    <div className="appear flex flex-wrap items-start gap-3 rounded-[var(--radius-card)] bg-signal-tint p-4 text-sm" role="alert">
      <Gauge size={20} className="mt-0.5 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{t(`quota.${key}.title`)}</p>
        <p className="mt-0.5 text-ink-soft">{t(`quota.${key}.body`, { limit: d.limit ?? 0 })}</p>
      </div>
      <Link href="/account/plan" className="btn-primary h-10">{t("seePlans")}</Link>
    </div>
  );
}

/** An error from an action: the upgrade notice for a used-up allowance, otherwise the message. */
export function ProblemNote({ error, fallback }: { error: unknown; fallback: string }) {
  const te = useTranslations("errors");
  if (!error) return null;
  if (isQuota(error)) return <QuotaNotice error={error} />;
  const code = error instanceof ApiError ? (error.problem.code ?? "") : "";
  return (
    <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">
      {code && te.has(code) ? te(code) : error instanceof ApiError ? error.problem.title : fallback}
    </p>
  );
}
