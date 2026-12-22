"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, ChevronDown, Lock, MessageCircle, ShieldCheck, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { AgentAllowance } from "@/components/deals/AgentAllowance";
import { DelayPicker, delayLabel } from "@/components/deals/DelayPicker";
import { StrategyPicker } from "@/components/deals/StrategyPicker";
import { ProblemNote } from "@/components/billing/bits";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import type { MyListingAgent, Strategy } from "@/lib/types";

/**
 * The AI agent for the account the person is acting as, opened from the gear in the messages bar. It opens as a
 * window of the bar, beside it, and leaves the rest of the page usable.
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
    setTimeout(close, window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 160);
  };
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  });
  // Focus moves into the window when it opens, so the keyboard and screen readers land on it.
  const box = useRef<HTMLElement>(null);
  useEffect(() => { box.current?.focus({ preventScroll: true }); }, []);
  const rows = useQuery({ queryKey: ["my-listing-agents"], queryFn: () => api<MyListingAgent[]>("/v1/me/listing-agents") });
  const [openId, setOpenId] = useState<string | null>(null);
  const on = rows.data?.filter((r) => r.agent_status === "active").length ?? 0;

  // A window of the messages bar, like a chat: it stands beside the bar and leaves the page as it is (no dimming,
  // nothing covered but its own corner). On a phone it rises from the bottom as a sheet.
  return (
    <section ref={box} tabIndex={-1} role="dialog" aria-modal="false" aria-labelledby="agent-sheet-title"
             className={`fixed inset-x-0 bottom-0 z-[2147483000] flex outline-none max-h-[85dvh] flex-col overflow-hidden rounded-t-2xl border border-line bg-surface shadow-[0_-8px_40px_rgba(0,0,0,0.28)] transition-[opacity,transform] duration-200 ease-out sm:inset-x-auto sm:end-[340px] sm:max-h-[min(640px,calc(100dvh-96px))] sm:w-[400px] ${leaving ? "translate-y-4 opacity-0" : "translate-y-0 opacity-100 motion-safe:animate-[agentIn_.2s_ease-out]"}`}>
      <style>{"@keyframes agentIn{from{opacity:0;transform:translateY(16px)}to{opacity:1;transform:none}}"}</style>
      <header className="flex items-center gap-3 border-b border-line px-4 py-3">
        <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-cobalt text-on-cobalt"><Bot size={17} /></span>
        <div className="min-w-0 flex-1">
          <h2 id="agent-sheet-title" className="text-sm font-bold leading-tight">{t("agentTitle")}</h2>
          <p className="truncate text-xs text-ink-soft">{t("forAccount", { name: actingName })}</p>
        </div>
        {rows.data && rows.data.length > 0 && (
          <span className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${on ? "bg-trust-tint text-trust" : "bg-canvas text-ink-soft"}`}>
            {t("onCount", { n: on, total: rows.data.length })}
          </span>
        )}
        <button type="button" className="btn-icon h-8 w-8" aria-label={t("close")} onClick={onClose}><X size={16} /></button>
      </header>
      <div className="flex-1 space-y-3 overflow-y-auto overscroll-contain p-4">
        <ul className="space-y-1.5 text-xs text-ink-soft">
          <li className="flex gap-2"><MessageCircle size={14} className="mt-0.5 shrink-0 text-cobalt" /> {t("scopeListings")}</li>
          <li className="flex gap-2"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-trust" /> {t("scopeName")}</li>
          <li className="flex gap-2"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-trust" /> {t("scopeNeverCloses")}</li>
        </ul>
        <AgentAllowance />
        <h3 className="pt-1 text-xs font-bold uppercase tracking-wide text-ink-soft">{t("yourListings")}</h3>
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
      <footer className="border-t border-line px-4 py-2.5 text-center">
        <Link href="/account/listings" className="text-xs font-semibold text-cobalt" onClick={onClose}>{t("allListings")}</Link>
      </footer>
    </section>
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
