"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bot, Lock, ShieldCheck } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { StrategyPicker } from "@/components/deals/StrategyPicker";
import { DelayPicker, delayLabel } from "@/components/deals/DelayPicker";
import { AgentAllowance } from "@/components/deals/AgentAllowance";
import { Link } from "@/i18n/routing";
import { ProblemNote } from "@/components/billing/bits";
import { api } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import type { Listing, ListingAgentInfo, Strategy } from "@/lib/types";

/** The seller's agent: answers every offer on this listing, never below the sealed lowest price. */
export default function ListingAgentPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("deals");
  const locale = useLocale();
  const qc = useQueryClient();
  const listing = useQuery({ queryKey: ["listing-edit", id], queryFn: () => api<Listing>(`/v1/listings/${id}`) });
  const agent = useQuery({
    queryKey: ["listing-agent", id],
    queryFn: () => api<ListingAgentInfo>(`/v1/listings/${id}/agent`),
  });
  const [floor, setFloor] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("balanced");
  const [delay, setDelay] = useState(0);
  const [error, setError] = useState<unknown>(null);
  const [saved, setSaved] = useState(false);
  const cur = listing.data?.price.currency ?? "EUR";
  const asking = listing.data?.price.amount ?? null;
  const money = (a: number | null) => (a == null ? "—" : formatMoney({ amount: a, currency: cur }, locale));

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSaved(false);
    const amount = toMinor(floor, cur);
    if (!amount) return;
    try {
      await api(`/v1/listings/${id}/agent`, { method: "PUT", body: { floor_amount: amount, strategy, reply_delay_minutes: delay } });
      setFloor("");
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["listing-agent", id] });
    } catch (err) {
      setError(err);
    }
  }
  async function stop() {
    await api(`/v1/listings/${id}/agent`, { method: "DELETE" }).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["listing-agent", id] });
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm font-semibold text-ink-soft hover:text-ink">
        <ArrowLeft size={16} className="rtl:rotate-180" /> {t("backToListings")}
      </Link>
      <header>
        <h1 className="flex items-center gap-2 text-[28px] font-bold"><Bot size={26} className="text-cobalt" /> {t("sellerAgentTitle")}</h1>
        <p className="mt-1 text-ink-soft">{listing.data?.title}</p>
        <p className="text-ink-soft">{t("asking")} <b className="tabular text-ink">{money(asking)}</b></p>
      </header>

      {agent.data?.active && (
        <div className="panel flex flex-wrap items-center gap-3 border-trust/40 bg-trust-tint p-4">
          <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-trust" />
          <p className="min-w-0 flex-1 text-sm">
            <b>{t("sellerAgentOn")}</b> {t("sellerAgentStats", { strategy: t(`strategyName.${agent.data.strategy ?? "balanced"}`), n: agent.data.negotiations_started ?? 0 })}
            {!!agent.data.reply_delay_minutes && <> {t("agentDelayLine", { delay: delayLabel(t, agent.data.reply_delay_minutes) })}</>}
          </p>
          <button type="button" className="chip" onClick={() => void stop()}>{t("pause")}</button>
        </div>
      )}

      <form onSubmit={submit} className="panel space-y-5 p-5 sm:p-6">
        <ol className="space-y-2 text-sm text-ink-soft">
          <li className="flex gap-2"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-trust" /> {t("sellerAgentHow1")}</li>
          <li className="flex gap-2"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-trust" /> {t("sellerAgentHow2")}</li>
          <li className="flex gap-2"><ShieldCheck size={17} className="mt-0.5 shrink-0 text-trust" /> {t("sellerAgentHow3")}</li>
        </ol>
        <div>
          <label className="label" htmlFor="floor">{t("minPrice")}</label>
          <input id="floor" className="field" inputMode="decimal" value={floor} onChange={(e) => setFloor(e.target.value)} required
                 placeholder={money(asking ? Math.round(asking * 0.9) : null) ?? ""} />
          <p className="hint flex items-center gap-1.5"><Lock size={12} /> {t("limitSealed")}</p>
        </div>
        <div>
          <p className="label">{t("strategy")}</p>
          <StrategyPicker value={strategy} onChange={setStrategy} />
        </div>
        <DelayPicker id="delay" value={delay} onChange={setDelay} />
        <AgentAllowance />
        <ProblemNote error={error} fallback={t("errorGeneric")} />
        {saved && <p className="rounded-lg bg-trust-tint p-3 text-sm text-trust" role="status">{t("sellerAgentSaved")}</p>}
        <button type="submit" className="btn-primary w-full"><Bot size={17} /> {agent.data?.active ? t("updateAgent") : t("startAgent")}</button>
      </form>

      {agent.data && <ListingReport report={agent.data.report} money={money} />}
    </div>
  );
}

/** Every negotiation on this listing, best offer first, with the highest and lowest offers across all of them. */
function ListingReport({ report, money }: { report: ListingAgentInfo["report"]; money: (a: number | null) => string | null }) {
  const t = useTranslations("deals");
  const status = (s: string) => (s === "open" ? t("open") : t(`status.${s}`));
  return (
    <section className="panel space-y-4 p-5 sm:p-6" aria-label={t("listingReportTitle")}>
      <h2 className="text-lg font-bold">{t("listingReportTitle")}</h2>
      {report.negotiations.length === 0 ? (
        <p className="text-sm text-ink-soft">{t("listingReportEmpty")}</p>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-[var(--radius-control)] bg-canvas p-3">
              <p className="text-xs text-ink-soft">{t("listingReportHigh")}</p>
              <p className="text-xl font-bold tabular">{money(report.highest_offer)}</p>
            </div>
            <div className="rounded-[var(--radius-control)] bg-canvas p-3">
              <p className="text-xs text-ink-soft">{t("listingReportLow")}</p>
              <p className="text-xl font-bold tabular">{money(report.lowest_offer)}</p>
            </div>
          </div>
          <ul className="divide-y divide-line">
            {report.negotiations.map((r) => (
              <li key={r.id}>
                <Link href={`/account/deals/${r.id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-3 hover:bg-canvas">
                  <span className="min-w-0 flex-1 font-semibold">
                    {r.counterpart_name}
                    {r.seller_mode === "agent" && <Bot size={13} className="ms-1 inline text-cobalt" aria-label={t("yourAgent")} />}
                  </span>
                  <span className="text-sm text-ink-soft">{t("listingReportOffers", { n: r.offers })}</span>
                  <span className="text-sm tabular">{t("listingReportBest", { amount: money(r.agreed_amount ?? r.best_offer) ?? "—" })}</span>
                  <span className="text-sm tabular text-ink-soft">{t("listingReportYours", { amount: money(r.my_last_offer) ?? "—" })}</span>
                  <span className="chip h-7 cursor-default text-xs">{status(r.status)}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
