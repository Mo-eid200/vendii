"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bot, Check, CheckCircle2, Hand, Handshake, Lock, MessageCircle, X } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { ProblemNote } from "@/components/billing/bits";
import { DealReviews } from "@/components/deals/DealReviews";
import { StrategyPicker } from "@/components/deals/StrategyPicker";
import { DelayPicker, delayLabel } from "@/components/deals/DelayPicker";
import { AgentAllowance } from "@/components/deals/AgentAllowance";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import { useRequireAuth } from "@/lib/useRequireAuth";
import type { NegotiationView, Offer, Side, Strategy } from "@/lib/types";

/** One negotiation: the gap closing, every offer (yours, theirs, your agents'), and what you can do now. */
export default function NegotiationRoom() {
  useRequireAuth();
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("deals");
  const locale = useLocale();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["negotiation", id],
    queryFn: () => api<NegotiationView>(`/v1/negotiations/${id}`),
    refetchInterval: 8_000,
  });
  const sp = useSearchParams();
  const [error, setError] = useState<unknown>(null);
  const n = q.data;
  if (!n) return <div className="skeleton h-72 rounded-[var(--radius-card)]" />;

  const cur = n.currency;
  const money = (a: number | null | undefined) => (a == null ? "—" : formatMoney({ amount: a, currency: cur }, locale) ?? "—");
  const me = n.my_side;
  const them: Side = me === "buyer" ? "seller" : "buyer";
  const pending = n.pending_offer_id ? n.offers.find((o) => o.id === n.pending_offer_id) ?? null : null;
  const last = n.offers.at(-1) ?? null;
  const myAgentOn = n[`${me}_mode`] === "agent";
  const refresh = () => qc.invalidateQueries({ queryKey: ["negotiation", id] });
  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await refresh();
      void qc.invalidateQueries({ queryKey: ["negotiations"] });
    } catch (e) {
      setError(e);
    }
  }

  return (
    <div className="space-y-6">
      <Link href="/account/deals" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-soft hover:text-ink">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {t("title")}
      </Link>
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-sm font-semibold text-ink-soft">{t(`side.${me}`)} <span className="text-ink-faint">/</span> {n.counterpart_name}</p>
          <h1 className="mt-1 text-[26px] font-bold leading-tight">
            <Link href={`/l/${n.public_code}`} className="hover:underline">{n.title}</Link>
          </h1>
          <p className="mt-1 text-ink-soft">{t("asking")} <b className="tabular text-ink">{money(n.price_amount)}</b></p>
        </div>
        <Link href={{ pathname: "/inbox", query: { c: n.conversation_id } }} className="btn-outline"><MessageCircle size={17} /> {t("openChat")}</Link>
      </header>

      {/* Plain disclosure: the other person is talking to an AI assistant, which can't close the deal. */}
      {(n[`${them}_mode`] === "agent" || n.offers.some((o) => o.from_side === them && o.made_by === "agent")) && (
        <div className="panel flex items-start gap-3 border-cobalt/30 bg-cobalt-tint p-4" role="note">
          <Bot size={20} className="mt-0.5 shrink-0 text-cobalt" />
          <div className="text-sm">
            <p className="font-bold">{t("aiDisclosureTitle", { name: n.counterpart_name })}</p>
            <p className="text-ink-soft">{t("aiDisclosureBody", { name: n.counterpart_name })}</p>
          </div>
        </div>
      )}

      <GapTrack n={n} money={money} />

      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <section aria-label={t("history")} className="panel p-5 sm:p-6">
          <h2 className="mb-4 font-bold">{t("history")}</h2>
          <ol className="space-y-2">
            {n.offers.map((o) => <OfferBubble key={o.id} o={o} mine={o.from_side === me} money={money} />)}
          </ol>
        </section>

        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          {n.status === "agreed" && (
            <div className="appear panel space-y-2 border-trust/40 bg-trust-tint p-5">
              <p className="flex items-center gap-2 font-bold text-trust"><CheckCircle2 size={20} /> {t("agreedTitle")}</p>
              <p className="display text-3xl font-bold tabular">{money(n.agreed_amount)}</p>
              <p className="text-sm text-ink-soft">{t("agreedBody")}</p>
            </div>
          )}

          {n.deal_id && <DealReviews dealId={n.deal_id} counterpartName={n.counterpart_name} />}

          <ReportCard n={n} me={me} them={them} money={money} />

          {n.status === "open" && pending && (
            <ConfirmCard n={n} pending={pending} me={me} money={money}
                         onDecide={(decision) => act(() => api(`/v1/negotiations/${id}/confirm`, { method: "POST", body: { decision } }))} />
          )}

          {n.status === "open" && !pending && last && last.from_side === them && last.status === "pending" && !myAgentOn && (
            <RespondCard offer={last} money={money} currency={cur} final={last.kind === "final_offer"}
                         onAccept={() => act(() => api(`/v1/offers/${last.id}/accept`, { method: "POST" }))}
                         onReject={() => act(() => api(`/v1/offers/${last.id}/reject`, { method: "POST" }))}
                         onCounter={(amount) => act(() => api(`/v1/negotiations/${id}/offers`, { method: "POST", body: { amount } }))} />
          )}

          {n.status === "open" && !pending && last && last.from_side === me && (
            <p className="panel p-4 text-sm text-ink-soft">{t("waitingFor", { name: n.counterpart_name })}</p>
          )}

          {n.status === "open" && !pending && (
            <AgentCard n={n} me={me} currency={cur} money={money}
                       onStart={(body) => act(() => api(`/v1/negotiations/${id}/mandate`, { method: "PUT", body }))}
                       onStop={() => act(() => api(`/v1/negotiations/${id}/mandate`, { method: "DELETE" }))} />
          )}
          <ProblemNote error={error ?? (sp.get("quota") ? new ApiError({ type: "", title: "", status: 402, code: "quota_exceeded",
                                                                          details: { metric: sp.get("quota") } }) : null)}
                       fallback={t("errorGeneric")} />
        </aside>
      </div>
    </div>
  );
}

type Money = (a: number | null | undefined) => string;

/** The two latest prices on one line, with the asking price as a tick: you can see the gap close. */
function GapTrack({ n, money }: { n: NegotiationView; money: Money }) {
  const t = useTranslations("deals");
  const latest = (side: Side) => [...n.offers].reverse().find((o) => o.from_side === side)?.amount ?? null;
  const buyer = latest("buyer");
  const seller = latest("seller");
  const asking = n.price_amount ?? n.list_amount;
  const proposed = n.pending_offer_id ? n.offers.find((o) => o.id === n.pending_offer_id)?.amount ?? null : null;
  const values = [buyer, seller, asking, n.agreed_amount].filter((v): v is number => v != null);
  if (values.length < 2) return null;
  const lo = Math.min(...values) * 0.97;
  const hi = Math.max(...values) * 1.01;
  const pos = (v: number) => `${((v - lo) / (hi - lo)) * 100}%`;
  const agreed = n.status === "agreed" && n.agreed_amount != null;
  const gap = buyer != null && seller != null ? Math.max(seller - buyer, 0) : null;
  return (
    <section aria-label={t("gapTitle")} className="panel p-5 sm:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-bold">{agreed ? t("gapClosed") : t("gapTitle")}</h2>
        {gap != null && !agreed && <p className="text-sm text-ink-soft">{t("gapLeft")} <b className="tabular text-ink">{money(gap)}</b></p>}
      </div>
      <div className="relative mt-14 mb-14 h-2 rounded-full bg-line" dir="ltr">
        {buyer != null && seller != null && !agreed && proposed == null && (
          <span className="absolute top-0 h-2 rounded-full bg-gradient-to-r from-cobalt/60 to-tier-orange/60"
                style={{ left: pos(Math.min(buyer, seller)), width: `calc(${pos(Math.max(buyer, seller))} - ${pos(Math.min(buyer, seller))})` }} />
        )}
        {asking != null && (
          <span className="absolute -top-2 h-6 w-px bg-ink-faint" style={{ left: pos(asking) }}>
            <span className="absolute top-7 -translate-x-1/2 whitespace-nowrap text-center text-xs text-ink-faint">{t("asking")}<br />{money(asking)}</span>
          </span>
        )}
        {agreed ? (
          <Marker at={pos(n.agreed_amount!)} tone="bg-trust" label={money(n.agreed_amount)} sub={t("agreedTitle")} />
        ) : proposed != null ? (
          <Marker at={pos(proposed)} tone="bg-signal" label={money(proposed)} sub={t("proposed")} />
        ) : (
          <>
            {buyer != null && <Marker at={pos(buyer)} tone="bg-cobalt" label={money(buyer)} sub={t(`sideShort.buyer`)} above />}
            {seller != null && <Marker at={pos(seller)} tone="bg-tier-orange" label={money(seller)} sub={t(`sideShort.seller`)} />}
          </>
        )}
      </div>
    </section>
  );
}

/** A price on the track. Buyer labels sit above the line and seller labels below, so close prices never collide. */
function Marker({ at, tone, label, sub, above = false }: { at: string; tone: string; label: string; sub: string; above?: boolean }) {
  return (
    <span className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 transition-[left] duration-700" style={{ left: at }}>
      <span className={`block h-5 w-5 rounded-full ring-4 ring-surface ${tone}`} />
      <span className={`absolute left-1/2 -translate-x-1/2 whitespace-nowrap text-center ${above ? "bottom-7 flex flex-col-reverse" : "top-7"}`}>
        <span className="block text-sm font-bold tabular">{label}</span>
        <span className="block text-xs text-ink-soft">{sub}</span>
      </span>
    </span>
  );
}

function OfferBubble({ o, mine, money }: { o: Offer; mine: boolean; money: Money }) {
  const t = useTranslations("deals");
  return (
    <li className={`appear flex ${mine ? "justify-end" : "justify-start"}`}>
      <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 ${mine ? "bg-cobalt-tint" : "bg-canvas ring-1 ring-line"}`}>
        <p className="flex items-center gap-1.5 text-xs font-semibold text-ink-soft">
          {o.made_by === "agent" && <Bot size={13} className="text-cobalt" />}
          {mine ? (o.made_by === "agent" ? t("yourAgent") : t("you")) : (o.made_by === "agent" ? t("theirAgent") : t(`sideShort.${o.from_side}`))}
          {o.kind === "final_offer" && <span className="rounded-full bg-signal/30 px-1.5 text-[10px] font-bold text-ink">{t("final")}</span>}
        </p>
        <p className="text-lg font-bold tabular">{money(o.amount)}</p>
        <p className="text-xs text-ink-faint">{t(`offerStatus.${o.status}`)}</p>
      </div>
    </li>
  );
}

function ConfirmCard({ n, pending, me, money, onDecide }: {
  n: NegotiationView; pending: Offer; me: Side; money: Money; onDecide(d: "confirm" | "decline"): void;
}) {
  const t = useTranslations("deals");
  const done = (s: Side) => n[`${s}_confirmed_at`] != null;
  return (
    <div className="appear panel space-y-4 p-5 ring-2 ring-signal/70">
      <p className="flex items-center gap-2 font-bold"><Handshake size={20} className="text-signal" /> {t("confirmTitle")}</p>
      <p className="display text-[34px] font-bold leading-none tabular">{money(pending.amount)}</p>
      <ul className="space-y-1.5 text-sm">
        {(["buyer", "seller"] as const).map((s) => (
          <li key={s} className="flex items-center gap-2">
            {done(s) ? <Check size={16} className="text-trust" /> : <span className="h-4 w-4 rounded-full border-2 border-dashed border-ink-faint" />}
            <span className={done(s) ? "" : "text-ink-soft"}>{s === me ? t("you") : t(`sideShort.${s}`)}</span>
            <span className="ms-auto text-xs text-ink-faint">{done(s) ? t("confirmed") : t("notYet")}</span>
          </li>
        ))}
      </ul>
      {!done(me) ? (
        <div className="flex gap-2">
          <button type="button" className="btn-primary flex-1" onClick={() => onDecide("confirm")}><Check size={17} /> {t("confirm")}</button>
          <button type="button" className="btn-outline" onClick={() => onDecide("decline")}><X size={17} /> {t("decline")}</button>
        </div>
      ) : <p className="text-sm text-ink-soft">{t("waitingOther")}</p>}
      <p className="text-xs text-ink-faint">{t("confirmNote")}</p>
    </div>
  );
}

function RespondCard({ offer, money, currency, final, onAccept, onReject, onCounter }: {
  offer: Offer; money: Money; currency: string; final: boolean;
  onAccept(): void; onReject(): void; onCounter(amount: number): void;
}) {
  const t = useTranslations("deals");
  const [text, setText] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const amount = toMinor(text, currency);
    if (amount) onCounter(amount);
  };
  return (
    <div className="appear panel space-y-4 p-5 ring-2 ring-cobalt/50">
      <p className="text-sm font-semibold text-ink-soft">{final ? t("theirFinal") : t("theirOffer")}</p>
      <p className="display text-[34px] font-bold leading-none tabular">{money(offer.amount)}</p>
      <div className="flex gap-2">
        <button type="button" className="btn-primary flex-1" onClick={onAccept}><Check size={17} /> {t("accept")}</button>
        <button type="button" className="btn-outline" onClick={onReject}><X size={17} /> {t("reject")}</button>
      </div>
      <form onSubmit={submit} className="flex gap-2">
        <input className="field flex-1" inputMode="decimal" placeholder={t("counterPlaceholder", { currency })} value={text}
               onChange={(e) => setText(e.target.value)} aria-label={t("counter")} />
        <button type="submit" className="btn-outline"><Hand size={16} /> {t("counter")}</button>
      </form>
    </div>
  );
}

function AgentCard({ n, me, currency, money, onStart, onStop }: {
  n: NegotiationView; me: Side; currency: string; money: Money;
  onStart(body: { reservation_amount: number; opening_amount: number; strategy: Strategy; reply_delay_minutes: number }): void;
  onStop(): void;
}) {
  const t = useTranslations("deals");
  const locale = useLocale();
  const on = n[`${me}_mode`] === "agent";
  const [limit, setLimit] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("balanced");
  const [delay, setDelay] = useState(0);
  const ownLast = [...n.offers].reverse().find((o) => o.from_side === me)?.amount;
  const opening = ownLast ?? n.price_amount ?? 0;
  if (on) {
    return (
      <div className="panel space-y-3 p-5">
        <p className="flex items-center gap-2 font-bold"><Bot size={19} className="text-cobalt" /> {t("agentWorking")}</p>
        <p className="text-sm text-ink-soft">{t("agentWorkingBody", { strategy: t(`strategyName.${n.my_agent?.strategy ?? "balanced"}`) })}</p>
        {!!n.my_agent?.reply_delay_minutes && (
          <p className="text-sm text-ink-soft">
            {t("agentDelayLine", { delay: delayLabel(t, n.my_agent.reply_delay_minutes) })}
            {n.my_agent.next_step_at && <> {t("agentNextAt", { time: new Date(n.my_agent.next_step_at).toLocaleString(locale, { weekday: "short", hour: "2-digit", minute: "2-digit" }) })}</>}
          </p>
        )}
        <p className="flex items-center gap-1.5 text-xs text-ink-faint"><Lock size={13} /> {t("limitSealed")}</p>
        <button type="button" className="btn-outline w-full" onClick={onStop}>{t("takeOver")}</button>
      </div>
    );
  }
  const submit = (e: FormEvent) => {
    e.preventDefault();
    const amount = toMinor(limit, currency);
    if (amount) onStart({ reservation_amount: amount, opening_amount: me === "buyer" ? Math.min(opening, amount) : Math.max(opening, amount),
                          strategy, reply_delay_minutes: delay });
  };
  return (
    <form onSubmit={submit} className="panel space-y-4 p-5">
      <div>
        <p className="flex items-center gap-2 font-bold"><Bot size={19} className="text-cobalt" /> {t("letAgent")}</p>
        <p className="mt-1 text-sm text-ink-soft">{t(me === "buyer" ? "letAgentBuyer" : "letAgentSeller")}</p>
      </div>
      <div>
        <label className="label" htmlFor="limit">{t(me === "buyer" ? "maxPrice" : "minPrice")}</label>
        <input id="limit" className="field" inputMode="decimal" value={limit} onChange={(e) => setLimit(e.target.value)} required
               placeholder={money(n.price_amount)} />
        <p className="hint flex items-center gap-1.5"><Lock size={12} /> {t("limitSealed")}</p>
      </div>
      <StrategyPicker value={strategy} onChange={setStrategy} />
      <DelayPicker id="delay" value={delay} onChange={setDelay} />
      <AgentAllowance />
      <button type="submit" className="btn-primary w-full"><Bot size={17} /> {t("startAgent")}</button>
      <p className="text-xs text-ink-faint">{t("agentNeverCloses")}</p>
    </form>
  );
}

/** The owner's summary of the talks so far: the other side's lowest and highest offers, your last one, the rounds. */
function ReportCard({ n, me, them, money }: { n: NegotiationView; me: Side; them: Side; money: Money }) {
  const t = useTranslations("deals");
  const theirs = n.offers.filter((o) => o.from_side === them).map((o) => o.amount);
  if (!theirs.length) return null;
  const mineLast = [...n.offers].reverse().find((o) => o.from_side === me)?.amount;
  const rows: [string, string][] = [
    [t("reportLow"), money(Math.min(...theirs))],
    [t("reportHigh"), money(Math.max(...theirs))],
    [t("reportYourLast"), money(mineLast)],
    [t("reportRounds"), t("reportRoundsValue", { n: n.round, max: n.max_rounds })],
  ];
  return (
    <section className="panel p-5" aria-label={t("reportTitle")}>
      <h2 className="mb-3 font-bold">{t("reportTitle")}</h2>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 text-sm">
        {rows.map(([k, v]) => (
          <div key={k}>
            <dt className="text-ink-soft">{k}</dt>
            <dd className="font-semibold tabular">{v}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
