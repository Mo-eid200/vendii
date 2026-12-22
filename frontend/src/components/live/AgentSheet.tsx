"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, ChevronDown, Lock, MessageCircle, ShieldCheck, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { AgentAllowance } from "@/components/deals/AgentAllowance";
import { DelayPicker, delayLabel } from "@/components/deals/DelayPicker";
import { StrategyPicker } from "@/components/deals/StrategyPicker";
import { ProblemNote } from "@/components/billing/bits";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import type { MyListingAgent, Strategy } from "@/lib/types";

/**
 * The AI agent for the account the person is acting as, opened from the gear in the messages bar.
 * One row per open listing: on or off, the lowest price (sealed: set again to change it), how far it steps down at a
 * time, how it negotiates and how long it waits before answering. It answers in listing chats only and never closes
 * a deal on its own.
 */
export function AgentSheet({ actingName, onClose: close }: { actingName: string; onClose(): void }) {
  const t = useTranslations("barSettings");
  const [leaving, setLeaving] = useState(false);
  const onClose = () => {
    if (leaving) return;
    setLeaving(true);
    setTimeout(close, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 200);
  };
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  });
  const rows = useQuery({ queryKey: ["my-listing-agents"], queryFn: () => api<MyListingAgent[]>("/v1/me/listing-agents") });
  const [openId, setOpenId] = useState<string | null>(null);
  const on = rows.data?.filter((r) => r.agent_status === "active").length ?? 0;

  return (
    <div className="fixed inset-0 z-[2147483000] flex justify-end" role="dialog" aria-modal="true" aria-labelledby="agent-sheet-title">
      <button type="button" aria-label={t("close")} onClick={onClose}
              className={`absolute inset-0 bg-ink/40 transition-opacity duration-200 ${leaving ? "opacity-0" : "opacity-100"}`} />
      <section className={`relative flex h-full w-full max-w-md flex-col bg-surface shadow-2xl transition-transform duration-200 ${leaving ? "translate-x-full rtl:-translate-x-full" : "translate-x-0"}`}>
        <header className="flex items-start gap-3 border-b border-line p-5">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-cobalt text-on-cobalt"><Bot size={20} /></span>
          <div className="min-w-0 flex-1">
            <h2 id="agent-sheet-title" className="text-lg font-bold">{t("agentTitle")}</h2>
            <p className="text-sm text-ink-soft">{t("forAccount", { name: actingName })}</p>
          </div>
          <button type="button" className="btn-icon" aria-label={t("close")} onClick={onClose}><X size={18} /></button>
        </header>
        <div className="flex-1 space-y-4 overflow-y-auto p-5">
          <ul className="space-y-2 rounded-[var(--radius-card)] bg-canvas p-4 text-sm text-ink-soft">
            <li className="flex gap-2"><MessageCircle size={16} className="mt-0.5 shrink-0 text-cobalt" /> {t("scopeListings")}</li>
            <li className="flex gap-2"><ShieldCheck size={16} className="mt-0.5 shrink-0 text-trust" /> {t("scopeName")}</li>
            <li className="flex gap-2"><ShieldCheck size={16} className="mt-0.5 shrink-0 text-trust" /> {t("scopeNeverCloses")}</li>
          </ul>
          <AgentAllowance />
          <div className="flex items-baseline justify-between">
            <h3 className="font-bold">{t("yourListings")}</h3>
            {rows.data && <span className="text-sm text-ink-soft">{t("onCount", { n: on, total: rows.data.length })}</span>}
          </div>
          {rows.isLoading && <p className="text-sm text-ink-soft">{t("loading")}</p>}
          {rows.data?.length === 0 && (
            <p className="rounded-[var(--radius-card)] border border-dashed border-line p-4 text-sm text-ink-soft">{t("noListings")}</p>
          )}
          <ul className="space-y-2">
            {rows.data?.map((r) => (
              <AgentRow key={r.id} row={r} open={openId === r.id} onToggle={() => setOpenId(openId === r.id ? null : r.id)} />
            ))}
          </ul>
        </div>
        <footer className="border-t border-line p-4 text-center">
          <Link href="/account/listings" className="text-sm font-semibold text-cobalt" onClick={onClose}>{t("allListings")}</Link>
        </footer>
      </section>
    </div>
  );
}

function AgentRow({ row, open, onToggle }: { row: MyListingAgent; open: boolean; onToggle(): void }) {
  const t = useTranslations("barSettings");
  const td = useTranslations("deals");
  const locale = useLocale();
  const qc = useQueryClient();
  const cur = row.price_currency ?? "EUR";
  const money = (a: number | null): string => (a == null ? "—" : formatMoney({ amount: a, currency: cur }, locale) ?? "—");
  const active = row.agent_status === "active";
  const [floor, setFloor] = useState("");
  const [first, setFirst] = useState(row.first_step_amount ? String(row.first_step_amount / 100) : "");
  const [step, setStep] = useState(row.min_step_amount ? String(row.min_step_amount / 100) : "");
  const [strategy, setStrategy] = useState<Strategy>(row.strategy ?? "balanced");
  const [delay, setDelay] = useState(row.reply_delay_minutes ?? 0);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);

  async function save(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaved(false);
    const amount = toMinor(floor, cur);
    if (!amount) return;
    setBusy(true);
    try {
      await api(`/v1/listings/${row.id}/agent`, {
        method: "PUT",
        body: {
          floor_amount: amount, strategy, reply_delay_minutes: delay,
          first_step_amount: first ? toMinor(first, cur) ?? 0 : 0, min_step_amount: step ? toMinor(step, cur) ?? 0 : 0,
        },
      });
      setFloor("");
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["my-listing-agents"] });
    } catch (err) {
      setError(err);
    } finally {
      setBusy(false);
    }
  }
  async function pause() {
    setBusy(true);
    await api(`/v1/listings/${row.id}/agent`, { method: "DELETE" }).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["my-listing-agents"] });
    setBusy(false);
  }

  return (
    <li className={`rounded-[var(--radius-card)] border ${active ? "border-trust/50" : "border-line"} bg-surface`}>
      <button type="button" onClick={onToggle} aria-expanded={open} className="flex w-full items-center gap-3 p-3 text-start">
        <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${active ? "animate-pulse bg-trust" : "bg-line-strong"}`} />
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold" dir="auto">{row.title}</span>
          <span className="block text-xs text-ink-soft">
            {money(row.price_amount)} · {active
              ? t("rowOn", { strategy: td(`strategyName.${row.strategy ?? "balanced"}`), n: row.negotiations_started })
              : row.agent_status === "paused" ? t("rowPaused") : t("rowOff")}
            {active && !!row.reply_delay_minutes && <> · {delayLabel(td, row.reply_delay_minutes)}</>}
          </span>
        </span>
        <ChevronDown size={18} className={`shrink-0 text-ink-soft transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open && (
        <form onSubmit={save} className="space-y-4 border-t border-line p-4">
          {!row.negotiable && <p className="rounded-lg bg-canvas p-2 text-xs text-ink-soft">{t("notNegotiable")}</p>}
          <div>
            <label className="label" htmlFor={`floor-${row.id}`}>{td("minPrice")}</label>
            <input id={`floor-${row.id}`} className="field" inputMode="decimal" value={floor} onChange={(e) => setFloor(e.target.value)} required
                   placeholder={row.price_amount ? money(Math.round(row.price_amount * 0.9)) : ""} />
            <p className="hint flex items-center gap-1.5"><Lock size={12} /> {row.floor_set ? t("floorSetAgain") : td("limitSealed")}</p>
          </div>
          <fieldset>
            <legend className="label">{t("stepDown")}</legend>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <label className="text-xs text-ink-soft" htmlFor={`first-${row.id}`}>{t("firstStep")}</label>
                <input id={`first-${row.id}`} className="field" inputMode="decimal" value={first} onChange={(e) => setFirst(e.target.value)}
                       placeholder={row.price_amount ? money(Math.round(row.price_amount * 0.1)) : ""} />
              </div>
              <div>
                <label className="text-xs text-ink-soft" htmlFor={`step-${row.id}`}>{t("smallestStep")}</label>
                <input id={`step-${row.id}`} className="field" inputMode="decimal" value={step} onChange={(e) => setStep(e.target.value)}
                       placeholder={row.price_amount ? money(Math.round(row.price_amount * 0.05)) : ""} />
              </div>
            </div>
            <p className="hint">{t("stepDownHint")}</p>
          </fieldset>
          <div>
            <p className="label">{td("strategy")}</p>
            <StrategyPicker value={strategy} onChange={setStrategy} />
          </div>
          <DelayPicker id={`delay-${row.id}`} value={delay} onChange={setDelay} />
          <ProblemNote error={error} fallback={td("errorGeneric")} />
          {saved && <p className="rounded-lg bg-trust-tint p-3 text-sm text-trust" role="status">{t("saved")}</p>}
          <div className="flex gap-2">
            <button type="submit" className="btn-primary flex-1" disabled={busy}><Bot size={17} /> {active ? td("updateAgent") : td("startAgent")}</button>
            {active && <button type="button" className="btn-outline" disabled={busy} onClick={() => void pause()}>{td("pause")}</button>}
          </div>
          <Link href={`/account/listings/${row.id}/agent`} className="block text-center text-sm font-semibold text-cobalt">{t("offersReport")}</Link>
        </form>
      )}
    </li>
  );
}
