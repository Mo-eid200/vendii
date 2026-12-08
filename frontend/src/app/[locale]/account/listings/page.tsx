"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, ChevronDown, Eye, Heart, MessageCircle, Plus, Sparkles, UsersRound } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { ViewsChart } from "@/components/account/ViewsChart";
import { Collapse } from "@/components/motion/Collapse";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { AssistResult } from "@/lib/types";

interface Row {
  id: string; public_code: string; status: string; title: string; price_amount: number | null; price_currency: string | null;
  quality_score: number | null; views: number | null; saves: number | null; conversations: number | null; expires_at: string | null;
  sector_key?: string; applications?: number;
}

const TABS = [undefined, "active", "draft", "pending_review", "paused", "sold"] as const;
const STATUS_STYLE: Record<string, string> = {
  active: "bg-trust-tint text-trust", draft: "bg-canvas text-ink-soft", pending_review: "bg-signal-tint text-ink",
  paused: "bg-canvas text-ink-soft", expired: "bg-danger-tint text-danger", rejected: "bg-danger-tint text-danger",
};

export default function AccountListingsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><AccountListings /></Suspense>;
}

function AccountListings() {
  const t = useTranslations("account");
  const tm = useTranslations("manage");
  const locale = useLocale();
  const qc = useQueryClient();
  const sp = useSearchParams();
  const [tab, setTab] = useState<(typeof TABS)[number]>(undefined);
  const [open, setOpen] = useState<string | null>(sp.get("open"));
  // Insights mount on first open and stay mounted so closing can animate.
  const [opened, setOpened] = useState<Set<string>>(() => new Set(sp.get("open") ? [sp.get("open")!] : []));
  const rows = useQuery({ queryKey: ["mine", tab], queryFn: () => api<Row[]>("/v1/me/listings", { query: { status: tab } }) });

  const renewId = sp.get("renew");
  const [renewing, setRenewing] = useState<string | null>(null);
  const [renewError, setRenewError] = useState<string | null>(null);
  async function renew(id: string) {
    setRenewing(id); setRenewError(null);
    await api(`/v1/listings/${id}/renew`, { method: "POST" })
      .catch((e: { message?: string }) => setRenewError(e?.message ?? t("renewFailed")));
    setRenewing(null);
    await qc.invalidateQueries({ queryKey: ["mine"] });
  }
  const daysLeft = (iso: string | null) => (iso ? Math.ceil((new Date(iso).getTime() - Date.now()) / 86_400_000) : null);

  async function setStatus(id: string, status: string) {
    await api(`/v1/listings/${id}/status`, { method: "POST", body: { status } }).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["mine"] });
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("nav.listings")}</h1>
        {Boolean(rows.data?.length) && <Link href="/sell" className="btn-primary"><Plus size={18} /> {t("newListing")}</Link>}
      </div>
      <div className="scroller" role="tablist">
        {TABS.map((k) => (
          <button key={k ?? "all"} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`chip shrink-0 ${tab === k ? "chip-on" : ""}`}>
            {t(`status.${k ?? "all"}`)}
          </button>
        ))}
      </div>
      {renewError && <p className="rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{renewError}</p>}
      {rows.isLoading && <div className="skeleton h-24" />}
      {rows.data?.length === 0 && (
        <div className="panel p-10 text-center">
          <p className="text-ink-soft">{t("noListings")}</p>
          <Link href="/sell" className="btn-primary mt-4">{t("newListing")}</Link>
        </div>
      )}
      <ul className="space-y-3">
        {rows.data?.map((r) => (
          <li key={r.id} className={`panel ${renewId === r.id ? "ring-2 ring-cobalt" : ""}`}>
            <div className="flex flex-wrap items-center gap-4 p-4">
              <div className="min-w-0 flex-1">
                <div className="flex items-center gap-2">
                  <span className={`badge h-6 px-2 text-xs ${STATUS_STYLE[r.status] ?? "bg-canvas text-ink-soft"}`}>{t(`status.${r.status}`)}</span>
                  {r.quality_score != null && <span className="text-xs text-ink-soft">{t("quality", { q: r.quality_score })}</span>}
                  {r.status === "active" && (daysLeft(r.expires_at) ?? 99) <= 14 && (
                    <span className={`text-xs font-semibold ${(daysLeft(r.expires_at) ?? 99) <= 3 ? "text-danger" : "text-ink-soft"}`}>
                      {t("endsIn", { days: Math.max(0, daysLeft(r.expires_at) ?? 0) })}
                    </span>
                  )}
                </div>
                <Link href={`/l/${r.public_code}`} className="mt-1 block truncate font-semibold hover:text-cobalt">{r.title || t("untitled")}</Link>
                <p className="text-sm text-ink-soft tabular">{formatMoney({ amount: r.price_amount, currency: r.price_currency }, locale) ?? "—"}</p>
              </div>
              <div className="flex gap-4 text-sm text-ink-soft tabular">
                <span className="inline-flex items-center gap-1" title={t("views")}><Eye size={15} />{r.views ?? 0}</span>
                <span className="inline-flex items-center gap-1" title={t("kpi.saves")}><Heart size={15} />{r.saves ?? 0}</span>
                <span className="inline-flex items-center gap-1" title={t("kpi.chats")}><MessageCircle size={15} />{r.conversations ?? 0}</span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {["active", "under_offer", "reserved"].includes(r.status) && (
                  <Link href={`/account/listings/${r.id}/promote`} className="chip border-transparent bg-cobalt text-on-cobalt hover:bg-cobalt-strong">
                    <Sparkles size={14} /> {t("promote")}
                  </Link>
                )}
                {r.sector_key === "jobs" && (
                  <Link href={`/account/listings/${r.id}/applicants`} className="chip border-transparent bg-trust-tint text-trust">
                    <UsersRound size={14} /> {t("applicants", { n: r.applications ?? 0 })}
                  </Link>
                )}
                {["active", "under_offer"].includes(r.status) && r.sector_key !== "jobs" && (
                  <Link href={`/account/listings/${r.id}/agent`} className="chip"><Bot size={14} /> {t("agent")}</Link>
                )}
                {r.status === "active" && <button className="chip" onClick={() => void setStatus(r.id, "paused")}>{tm("pause")}</button>}
                {r.status === "paused" && <button className="chip" onClick={() => void setStatus(r.id, "active")}>{tm("activate")}</button>}
                {(r.status === "expired" || (r.status === "active" && (daysLeft(r.expires_at) ?? 99) <= 14)) && (
                  <button className="chip border-transparent bg-trust text-white hover:opacity-90" disabled={renewing === r.id} onClick={() => void renew(r.id)}>
                    {t("renew")}
                  </button>
                )}
                {["active", "under_offer", "reserved"].includes(r.status) && <button className="chip" onClick={() => void setStatus(r.id, "sold")}>{tm("sold")}</button>}
                <button className="btn-icon" aria-expanded={open === r.id} aria-label={t("details")} onClick={() => { setOpened((o) => new Set(o).add(r.id)); setOpen(open === r.id ? null : r.id); }}>
                  <ChevronDown size={18} className={`transition-transform ${open === r.id ? "rotate-180" : ""}`} />
                </button>
              </div>
            </div>
            <Collapse open={open === r.id}>{opened.has(r.id) && <ListingInsights id={r.id} />}</Collapse>
          </li>
        ))}
      </ul>
    </div>
  );
}

function ListingInsights({ id }: { id: string }) {
  const t = useTranslations("account");
  const ta = useTranslations("assist");
  const stats = useQuery({
    queryKey: ["listing-stats", id],
    queryFn: () => api<{ daily: { day: string; views: number }[] }>(`/v1/me/listings/${id}/stats`, { query: { days: 30 } }),
  });
  const assist = useQuery({ queryKey: ["assist", id], queryFn: () => api<AssistResult>(`/v1/listings/${id}/assist`) });
  return (
    <div className="grid gap-4 border-t border-line p-4 lg:grid-cols-[minmax(0,1fr)_320px]">
      {stats.data ? <ViewsChart data={stats.data.daily.map((d) => ({ day: d.day, views: Number(d.views) }))} title={t("views30")} /> : <div className="skeleton h-48" />}
      <div className="panel p-4">
        <p className="flex items-baseline justify-between"><span className="font-bold">{ta("title")}</span>
          {assist.data && <span className="text-sm text-ink-soft tabular">{ta("score", { q: assist.data.quality })}</span>}</p>
        <ul className="mt-3 space-y-2 text-sm">
          {assist.data?.tips.slice(0, 6).map((tip, i) => (
            <li key={i} className="flex gap-2">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${tip.severity === "block" ? "bg-danger" : tip.severity === "warn" ? "bg-signal" : "bg-line-strong"}`} />
              <span>{ta(`tips.${tip.code}`, { label: tip.label ?? "", have: tip.have ?? 0, recommended: tip.recommended ?? 0 })}</span>
            </li>
          ))}
          {assist.data && assist.data.tips.length === 0 && <li className="text-trust">{ta("perfect")}</li>}
        </ul>
      </div>
    </div>
  );
}
