"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bot, Lock, ShieldCheck } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { StrategyPicker } from "@/components/deals/StrategyPicker";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import type { Listing, Strategy } from "@/lib/types";

/** The seller's agent: answers every offer on this listing, never below the sealed lowest price. */
export default function ListingAgentPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("deals");
  const locale = useLocale();
  const qc = useQueryClient();
  const listing = useQuery({ queryKey: ["listing-edit", id], queryFn: () => api<Listing>(`/v1/listings/${id}`) });
  const agent = useQuery({
    queryKey: ["listing-agent", id],
    queryFn: () => api<{ active: boolean; strategy?: Strategy; negotiations_started?: number }>(`/v1/listings/${id}/agent`),
  });
  const [floor, setFloor] = useState("");
  const [strategy, setStrategy] = useState<Strategy>("balanced");
  const [error, setError] = useState<string | null>(null);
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
      await api(`/v1/listings/${id}/agent`, { method: "PUT", body: { floor_amount: amount, strategy } });
      setFloor("");
      setSaved(true);
      await qc.invalidateQueries({ queryKey: ["listing-agent", id] });
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("errorGeneric"));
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
        {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
        {saved && <p className="rounded-lg bg-trust-tint p-3 text-sm text-trust" role="status">{t("sellerAgentSaved")}</p>}
        <button type="submit" className="btn-primary w-full"><Bot size={17} /> {agent.data?.active ? t("updateAgent") : t("startAgent")}</button>
      </form>
    </div>
  );
}
