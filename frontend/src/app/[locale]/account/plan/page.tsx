"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CreditCard, FlaskConical, ReceiptText } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useState } from "react";
import { Meter, PlanCard, ProblemNote } from "@/components/billing/bits";
import { Collapse } from "@/components/motion/Collapse";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney, intlLocale } from "@/lib/format";
import type { MyPlan } from "@/lib/types";

interface Me { accounts: { id: string; kind: string; display_name: string; role: string | null }[] }

/** The account's plan, this month's allowances, and the plans it can move to (a person's or a business's). */
export default function PlanRoute() {
  return <Suspense fallback={<div className="skeleton h-72" />}><PlanPage /></Suspense>;
}

function PlanPage() {
  const t = useTranslations("billing");
  const locale = useLocale();
  const qc = useQueryClient();
  const sp = useSearchParams();
  const me = useQuery({ queryKey: ["me-accounts"], queryFn: () => api<Me>("/v1/me") });
  const accounts = (me.data?.accounts ?? []).filter((a) => a.kind === "individual" || ["owner", "admin", "manager", "agent"].includes(a.role ?? ""));
  const [acting, setActing] = useState<string | undefined>(sp.get("account") ?? undefined);
  const current = accounts.find((a) => a.id === acting) ?? accounts[0];
  const actingHeader = current?.kind === "organization" ? current.id : undefined;
  const canBuy = current?.kind === "individual" || ["owner", "admin"].includes(current?.role ?? "");
  const q = useQuery({
    queryKey: ["my-plan", current?.id],
    queryFn: () => api<MyPlan>("/v1/me/plan", { actingAccount: actingHeader }),
    enabled: Boolean(current),
  });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [pending, setPending] = useState<{ id: string; code: string; plan: string } | null>(null);
  const [done, setDone] = useState<string | null>(sp.get("paid"));
  const refresh = () => qc.invalidateQueries({ queryKey: ["my-plan"] });

  useEffect(() => { setPending(null); setError(null); }, [current?.id]);

  async function choose(planKey: string) {
    setBusy(planKey);
    setError(null);
    try {
      const r = await api<{ subscription_id: string; code: string; redirect_url: string | null }>("/v1/me/plan/checkout",
        { method: "POST", body: { plan_key: planKey }, actingAccount: actingHeader });
      if (r.redirect_url) window.location.href = r.redirect_url;
      else setPending({ id: r.subscription_id, code: r.code, plan: planKey });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  async function payTest() {
    if (!pending) return;
    setBusy("pay");
    try {
      await api(`/v1/subscriptions/${pending.id}/pay-test`, { method: "POST", body: {}, actingAccount: actingHeader });
      setDone(pending.code);
      setPending(null);
      await refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }
  async function toggleRenewal(stop: boolean) {
    setBusy("cancel");
    try {
      await api(`/v1/me/plan/${stop ? "cancel" : "resume"}`, { method: "POST", body: {}, actingAccount: actingHeader });
      await refresh();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  const d = q.data;
  if (!current || !d) return <div className="space-y-4"><div className="skeleton h-28" /><div className="skeleton h-40" /><div className="skeleton h-72" /></div>;
  const date = (iso: string) => new Intl.DateTimeFormat(intlLocale(locale), { day: "numeric", month: "long", year: "numeric" }).format(new Date(iso));
  const plan = d.plan;
  const paid = Boolean(plan && plan.price_amount > 0 && plan.ends_at);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("title")}</h1>
        {accounts.length > 1 && (
          <select className="field h-11 w-auto" value={current.id} onChange={(e) => setActing(e.target.value)} aria-label={t("whichAccount")}>
            {accounts.map((a) => <option key={a.id} value={a.id}>{a.display_name}</option>)}
          </select>
        )}
      </div>

      {done && (
        <div className="appear flex items-center gap-3 rounded-[var(--radius-card)] bg-trust-tint p-4" role="status">
          <CheckCircle2 size={22} className="shrink-0 text-trust" />
          <p className="min-w-0 flex-1 text-sm"><b>{t("paidTitle")}</b> {t("paidBody", { code: done })}</p>
          <button type="button" className="chip" onClick={() => setDone(null)}>{t("dismiss")}</button>
        </div>
      )}

      <section className="panel flex flex-wrap items-center gap-4 p-5" aria-labelledby="now">
        <div className="min-w-0 flex-1">
          <p className="text-sm text-ink-soft">{t("yourPlan")}</p>
          <h2 id="now" className="text-2xl font-bold">{plan?.name ?? "—"}</h2>
          <p className="mt-1 text-sm text-ink-soft">
            {!paid ? t("freeForever")
              : plan!.cancel_at_period_end ? t("endsOn", { date: date(plan!.ends_at!) })
              : t("paidUntil", { date: date(plan!.ends_at!) })}
          </p>
        </div>
        {paid && canBuy && (
          <div className="flex flex-wrap gap-2">
            <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void choose(plan!.key)}>
              <CreditCard size={17} /> {t("renew")}
            </button>
            <button type="button" className="btn-outline" disabled={busy !== null} onClick={() => void toggleRenewal(!plan!.cancel_at_period_end)}>
              {plan!.cancel_at_period_end ? t("keepPlan") : t("stopAtEnd")}
            </button>
          </div>
        )}
      </section>

      <section aria-labelledby="usage" className="space-y-3">
        <div className="flex flex-wrap items-baseline gap-2">
          <h2 id="usage" className="me-auto text-lg font-bold">{t("thisMonth")}</h2>
          <p className="text-sm text-ink-soft">{t("resetsOn", { date: date(d.resets_at) })}</p>
        </div>
        <div className="grid gap-3 sm:grid-cols-2">
          <Meter metric="agent_negotiations" m={d.meters.agent_negotiations} />
          <Meter metric="ai_credits" m={d.meters.ai_credits} />
        </div>
        <p className="text-sm text-ink-faint">{t("whenUsedUp")}</p>
      </section>

      <Collapse open={Boolean(pending)}>
        {pending && (
          <div className="panel flex flex-wrap items-center gap-3 border-signal/40 p-4">
            <FlaskConical size={20} className="shrink-0" />
            <p className="min-w-0 flex-1 text-sm">{t("testPayment", { code: pending.code })}</p>
            <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void payTest()}>{t("payTest")}</button>
          </div>
        )}
      </Collapse>
      <ProblemNote error={error} fallback={t("errorGeneric")} />

      <section aria-labelledby="plans" className="space-y-3">
        <h2 id="plans" className="text-lg font-bold">{d.account.kind === "organization" ? t("plansBusiness") : t("plansPeople")}</h2>
        {!canBuy && <p className="text-sm text-ink-soft">{t("ownerOnly")}</p>}
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
          {d.options.map((p) => {
            const isCurrent = p.key === plan?.key;
            return (
              <PlanCard key={p.key} plan={p} current={isCurrent} action={
                p.price_amount > 0 && canBuy && !(isCurrent && paid) ? (
                  <button type="button" className="btn-primary w-full" disabled={busy !== null} onClick={() => void choose(p.key)}>
                    {busy === p.key ? t("opening") : t("switchTo", { name: p.name })}
                  </button>
                ) : null
              } />
            );
          })}
        </div>
        <p className="text-sm text-ink-faint">{t("noAutoCharge")} <Link href="/pricing" className="font-semibold text-cobalt hover:underline">{t("comparePlans")}</Link></p>
      </section>

      {d.history.length > 0 && (
        <section aria-labelledby="history" className="space-y-2">
          <h2 id="history" className="flex items-center gap-2 text-lg font-bold"><ReceiptText size={18} /> {t("history")}</h2>
          <ul className="panel divide-y divide-line">
            {d.history.map((h) => (
              <li key={h.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3 text-sm">
                <span className="font-semibold tabular">{h.public_code}</span>
                <span className="me-auto text-ink-soft">{d.options.find((o) => o.key === h.plan_key)?.name ?? h.plan_key} · {date(h.current_period_start)} – {date(h.current_period_end)}</span>
                <span className="tabular">{formatMoney({ amount: h.amount, currency: h.currency }, locale)}</span>
                <span className="chip h-6 px-2 text-xs">{t.has(`status.${h.status}`) ? t(`status.${h.status}`) : h.status}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
