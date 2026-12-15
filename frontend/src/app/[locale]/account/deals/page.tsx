"use client";

import { useQuery } from "@tanstack/react-query";
import { Bot, CheckCircle2, CircleDot, Handshake, Radar, Star } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Segmented } from "@/components/motion/Segmented";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { Hunt, NegotiationRow } from "@/lib/types";

type Role = "all" | "buying" | "selling";

/** Every offer you made or received, what your agents are doing, and what is waiting for you. */
export default function DealsPage() {
  const t = useTranslations("deals");
  const locale = useLocale();
  const [role, setRole] = useState<Role>("all");
  const list = useQuery({
    queryKey: ["negotiations", role],
    queryFn: () => api<NegotiationRow[]>("/v1/me/negotiations", { query: { role } }),
    refetchInterval: 20_000,
  });
  const hunts = useQuery({ queryKey: ["hunts"], queryFn: () => api<Hunt[]>("/v1/me/hunts") });
  const toReview = useQuery({ queryKey: ["reviews-to-write"],
    queryFn: () => api<{ items: { id: string; code: string; negotiation_id: string | null; title: string | null }[] }>("/v1/me/reviews/to-write") });
  const tr = useTranslations("reviews");
  const rows = list.data ?? [];
  const waiting = rows.filter((r) => r.needs_me);
  const open = rows.filter((r) => r.status === "open" && !r.needs_me);
  const closed = rows.filter((r) => r.status !== "open");
  const money = (a: number | null, c: string | null) => (a == null ? "—" : formatMoney({ amount: a, currency: c ?? "EUR" }, locale));

  return (
    <div className="space-y-8">
      <header className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-[30px] font-bold">{t("title")}</h1>
          <p className="mt-1 max-w-xl text-ink-soft">{t("subtitle")}</p>
        </div>
        <Segmented<Role> value={role} onChange={setRole} label={t("title")}
                   options={(["all", "buying", "selling"] as const).map((r) => ({ value: r, label: t(`role.${r}`) }))} />
      </header>

      {(toReview.data?.items.length ?? 0) > 0 && (
        <section className="appear panel space-y-2 p-5 ring-2 ring-signal/50">
          <p className="flex items-center gap-2 font-bold"><Star size={18} className="fill-signal text-signal" /> {tr("waitingTitle", { count: toReview.data!.items.length })}</p>
          <ul className="flex flex-wrap gap-2">
            {toReview.data!.items.map((d) => (
              <li key={d.id}>
                <Link href={d.negotiation_id ? `/account/deals/${d.negotiation_id}` : "/account/deals"} className="chip h-9">
                  {d.title ?? d.code} · {tr("rateNow")}
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {waiting.length > 0 && (
        <section aria-labelledby="waiting" className="space-y-3">
          <h2 id="waiting" className="flex items-center gap-2 text-lg font-bold"><CircleDot size={18} className="text-signal" /> {t("waiting")}</h2>
          <ul className="space-y-2">{waiting.map((r) => <Row key={r.id} r={r} money={money} highlight />)}</ul>
        </section>
      )}

      <section aria-labelledby="open" className="space-y-3">
        <h2 id="open" className="text-lg font-bold">{t("open")}</h2>
        {open.length ? <ul className="space-y-2">{open.map((r) => <Row key={r.id} r={r} money={money} />)}</ul>
          : !list.isLoading && <p className="panel p-6 text-ink-soft">{t("noneOpen")}</p>}
      </section>

      <section aria-labelledby="hunts" className="space-y-3">
        <div className="flex items-center justify-between gap-3">
          <h2 id="hunts" className="flex items-center gap-2 text-lg font-bold"><Radar size={18} className="text-cobalt" /> {t("huntsTitle")}</h2>
          <Link href="/account/saved" className="text-sm font-semibold text-cobalt">{t("newHunt")}</Link>
        </div>
        {hunts.data?.length ? (
          <ul className="grid gap-3 sm:grid-cols-2">
            {hunts.data.map((h) => (
              <li key={h.id} className="panel p-4">
                <div className="flex items-center gap-2">
                  <span className={`h-2 w-2 rounded-full ${h.status === "active" ? "bg-trust animate-pulse" : "bg-ink-faint"}`} />
                  <span className="min-w-0 flex-1 truncate font-semibold" dir="auto">{h.search_name ?? h.natural_query ?? t("huntUnnamed")}</span>
                  <span className="text-xs text-ink-soft">{t(`strategyName.${h.strategy}`)}</span>
                </div>
                <p className="mt-2 text-sm text-ink-soft">
                  {t("huntStats", { open: h.open_now, started: h.negotiations_started, agreed: h.agreed })}
                </p>
              </li>
            ))}
          </ul>
        ) : <p className="panel p-6 text-sm text-ink-soft">{t("noHunts")}</p>}
      </section>

      {closed.length > 0 && (
        <section aria-labelledby="closed" className="space-y-3">
          <h2 id="closed" className="text-lg font-bold">{t("closed")}</h2>
          <ul className="space-y-2">{closed.map((r) => <Row key={r.id} r={r} money={money} />)}</ul>
        </section>
      )}
    </div>
  );
}

function Row({ r, money, highlight = false }: { r: NegotiationRow; money: (a: number | null, c: string | null) => string | null; highlight?: boolean }) {
  const t = useTranslations("deals");
  const cover = mediaUrl(r.cover?.url ?? r.cover?.key);
  const agentOn = r[`${r.my_side}_mode`] === "agent";
  const status = r.status === "agreed" ? "agreed" : r.pending_offer_id ? "confirm" : r.needs_me ? "yourTurn" : r.status === "open" ? "theirTurn" : r.status;
  return (
    <li>
      <Link href={`/account/deals/${r.id}`}
            className={`panel lift flex items-center gap-4 p-3 pe-4 ${highlight ? "ring-2 ring-signal/70" : ""}`}>
        <span className="relative h-16 w-20 shrink-0 overflow-hidden rounded-xl bg-line">
          {/* eslint-disable-next-line @next/next/no-img-element -- media CDN variant */}
          {cover && <img src={cover} alt="" className="h-full w-full object-cover" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-2 text-xs font-semibold text-ink-soft">
            <span>{t(`side.${r.my_side}`)}</span> <span className="text-ink-faint">/</span> <span>{r.counterpart_name}</span>
            {r.from_hunt && <span className="inline-flex items-center gap-1 text-cobalt"><Radar size={12} /> {t("byHunt")}</span>}
          </span>
          <span className="block truncate font-semibold">{r.title}</span>
          <span className="mt-0.5 flex flex-wrap items-center gap-x-3 text-sm text-ink-soft">
            <span>{t("asking")} <b className="tabular text-ink">{money(r.price_amount, r.price_currency)}</b></span>
            {r.last_amount != null && (
              <span>{t("lastOffer")} <b className="tabular text-ink">{money(r.agreed_amount ?? r.last_amount, r.currency)}</b>
                {r.last_made_by === "agent" && <Bot size={13} className="ms-1 inline text-cobalt" aria-label={t("agent")} />}</span>
            )}
          </span>
        </span>
        <span className="flex shrink-0 flex-col items-end gap-1.5">
          <StatusChip status={status} />
          {agentOn && <span className="inline-flex items-center gap-1 text-xs font-semibold text-cobalt"><Bot size={13} /> {t("agentOn")}</span>}
        </span>
      </Link>
    </li>
  );
}

function StatusChip({ status }: { status: string }) {
  const t = useTranslations("deals");
  const style: Record<string, string> = {
    confirm: "bg-signal text-[#1a1d24]", yourTurn: "bg-cobalt text-on-cobalt", theirTurn: "bg-ink/8 text-ink-soft",
    agreed: "bg-trust text-white", no_agreement: "bg-ink/8 text-ink-soft", expired: "bg-ink/8 text-ink-soft", cancelled: "bg-ink/8 text-ink-soft",
  };
  return (
    <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${style[status] ?? "bg-ink/8 text-ink-soft"}`}>
      {status === "agreed" ? <CheckCircle2 size={13} /> : status === "confirm" ? <Handshake size={13} /> : null}
      {t(`status.${status}`)}
    </span>
  );
}
