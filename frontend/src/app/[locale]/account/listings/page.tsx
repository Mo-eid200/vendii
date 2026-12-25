"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BarChart3, BedDouble, Bot, Box, CheckCircle2, Eye, Heart, KeyRound, MessageCircle, MoreHorizontal, Pause, Pencil, Play, Plus,
  RotateCcw, ShieldCheck, Sparkles, Trash2, UserRoundCheck, UsersRound,
} from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState, type ReactNode } from "react";
import { ViewsChart } from "@/components/account/ViewsChart";
import { Collapse } from "@/components/motion/Collapse";
import { Link } from "@/i18n/routing";
import { isManager, isSeller } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { usePresence } from "@/lib/motion";
import type { AssistResult } from "@/lib/types";
import { useWorkspace } from "@/lib/workspace";

interface Row {
  id: string; public_code: string; status: string; status_reason: string | null; title: string;
  price_amount: number | null; price_currency: string | null; transaction_type: string | null;
  quality_score: number | null; views: number | null; saves: number | null; conversations: number | null;
  expires_at: string | null; removes_at: string | null; sector_key?: string; applications?: number;
  agent_user_id?: string | null; owned?: boolean;
  /** In a business: the colleague who handles it, and whether this person may change it (managers: all). */
  handler_user_id?: string | null; handler_name?: string | null; can_manage?: boolean;
}

interface Colleague { user_id: string; role: string; display_name: string | null; email: string | null }

const TABS = [undefined, "active", "draft", "pending_review", "paused", "expired", "rejected", "sold", "rented"] as const;
const STATUS_STYLE: Record<string, string> = {
  active: "bg-trust-tint text-trust", draft: "bg-canvas text-ink-soft", pending_review: "bg-signal-tint text-ink",
  paused: "bg-canvas text-ink-soft", expired: "bg-danger-tint text-danger", rejected: "bg-danger-tint text-danger",
  sold: "bg-canvas text-ink-soft", rented: "bg-canvas text-ink-soft",
};
// Mirrors the server's rules (listing/domain.py): what the owner may do from each status.
const PUBLIC = ["active", "under_offer", "reserved"];
const EDITABLE = ["draft", "rejected", "active", "paused", "expired"];
const DELETABLE = ["draft", "paused", "expired", "sold", "rented", "rejected", "active"];

export default function AccountListingsPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><AccountListings /></Suspense>;
}

function AccountListings() {
  const t = useTranslations("account");
  const locale = useLocale();
  const qc = useQueryClient();
  const sp = useSearchParams();
  const [tab, setTab] = useState<(typeof TABS)[number]>(undefined);
  const [mineOnly, setMineOnly] = useState(false);
  const [open, setOpen] = useState<string | null>(sp.get("open"));
  // Insights mount on first open and stay mounted so closing can animate.
  const [opened, setOpened] = useState<Set<string>>(() => new Set(sp.get("open") ? [sp.get("open")!] : []));
  const ws = useWorkspace();
  // In a business everyone sees all of its listings; "Mine" keeps the ones this person handles.
  const inBusiness = ws.mode === "business";
  const handled = inBusiness && mineOnly ? "me" : undefined;
  const rows = useQuery({
    queryKey: ["mine", tab, handled],
    queryFn: () => api<Row[]>("/v1/me/listings", { query: { status: tab, handled } }),
  });
  // An agency's managers pick which agent handles each property; the agent's name then shows on the company page.
  const pickAgent = ws.mode === "business" && isManager(ws.business?.role);
  const colleagues = useQuery({
    queryKey: ["business-members", ws.business?.account_id],
    queryFn: () => api<{ items: Colleague[] }>("/v1/business/members"),
    enabled: pickAgent,
  });
  const agents = (colleagues.data?.items ?? []).filter((m) => isSeller(m.role));

  const renewId = sp.get("renew");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<{ id: string; text: string } | null>(null);
  const daysLeft = (iso: string | null) => (iso ? Math.ceil((new Date(iso).getTime() - Date.now()) / 86_400_000) : null);

  function explain(e: unknown): string {
    if (e instanceof ApiError) {
      if (e.problem.code === "incomplete") return t("actions.errIncomplete");
      if (e.status === 403) return t("actions.errForbidden");
      return e.problem.title || t("actions.errGeneric");
    }
    return t("actions.errGeneric");
  }

  async function run(id: string, call: () => Promise<unknown>) {
    setBusy(id); setError(null);
    try {
      await call();
    } catch (e) {
      setError({ id, text: explain(e) });
    } finally {
      setBusy(null);
      await qc.invalidateQueries({ queryKey: ["mine"] });
    }
  }
  const setStatus = (id: string, status: string) =>
    run(id, () => api(`/v1/listings/${id}/status`, { method: "POST", body: { status } }));
  const renew = (id: string) => run(id, () => api(`/v1/listings/${id}/renew`, { method: "POST" }));
  const setAgent = (id: string, userId: string) =>
    run(id, () => api(`/v1/listings/${id}/assignee`, { method: "PUT", body: { user_id: userId || null } }));
  function remove(r: Row) {
    if (!window.confirm(t("actions.deleteConfirm", { title: r.title || t("untitled") }))) return;
    void setStatus(r.id, "archived");
  }
  function toggleStats(id: string) {
    setOpened((o) => new Set(o).add(id));
    setOpen(open === id ? null : id);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("nav.listings")}</h1>
        {Boolean(rows.data?.length) && <Link href="/sell" className="btn-primary"><Plus size={18} /> {t("newListing")}</Link>}
      </div>
      <div className="scroller" role="tablist">
        {inBusiness && (
          <button type="button" aria-pressed={mineOnly} onClick={() => setMineOnly((m) => !m)}
                  className={`chip shrink-0 ${mineOnly ? "chip-on" : ""}`}>
            <UserRoundCheck size={14} /> {t("filterMine")}
          </button>
        )}
        {TABS.map((k) => (
          <button key={k ?? "all"} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} className={`chip shrink-0 ${tab === k ? "chip-on" : ""}`}>
            {t(`status.${k ?? "all"}`)}
          </button>
        ))}
      </div>
      {rows.isLoading && <div className="skeleton h-24" />}
      {rows.isError && <p className="rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{t("actions.errGeneric")}</p>}
      {rows.data?.length === 0 && (
        <div className="panel p-10 text-center">
          <p className="text-ink-soft">{t("noListings")}</p>
          <Link href="/sell" className="btn-primary mt-4">{t("newListing")}</Link>
        </div>
      )}
      <ul className="space-y-3">
        {rows.data?.map((r) => {
          const left = daysLeft(r.expires_at);
          const removesIn = daysLeft(r.removes_at);
          const isRent = r.transaction_type?.startsWith("rent") ?? false;
          // A colleague's listing in a business shows read-only: only the one who handles it, or a manager, changes it.
          const mayChange = r.can_manage !== false;
          const canEdit = mayChange && EDITABLE.includes(r.status);
          // A listing that isn't public has no public page yet; its owner opens it where it can be changed.
          const href = PUBLIC.includes(r.status) ? `/l/${r.public_code}` : canEdit ? `/sell?edit=${r.id}` : null;
          // Homes and vehicles both get a handler picked per listing (job posts are handled by whoever hires).
          const assignable = r.sector_key === "real_estate" || r.sector_key === "vehicles";
          const showHandler = inBusiness && !(pickAgent && r.owned && assignable && agents.length > 0);
          return (
            <li key={r.id} className={`panel ${renewId === r.id ? "ring-2 ring-cobalt" : ""}`}>
              <div className="flex flex-wrap items-center gap-4 p-4">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`badge h-6 px-2 text-xs ${STATUS_STYLE[r.status] ?? "bg-canvas text-ink-soft"}`}>{t(`status.${r.status}`)}</span>
                    {r.quality_score != null && <span className="text-xs text-ink-soft">{t("quality", { q: r.quality_score })}</span>}
                    {r.status === "active" && (left ?? 99) <= 14 && (
                      <span className={`text-xs font-semibold ${(left ?? 99) <= 3 ? "text-danger" : "text-ink-soft"}`}>
                        {t("endsIn", { days: Math.max(0, left ?? 0) })}
                      </span>
                    )}
                    {removesIn != null && (
                      <span className="text-xs text-ink-soft">{t("actions.removesIn", { days: Math.max(0, removesIn) })}</span>
                    )}
                  </div>
                  {href
                    ? <Link href={href} className="mt-1 block truncate font-semibold hover:text-cobalt">{r.title || t("untitled")}</Link>
                    : <p className="mt-1 truncate font-semibold">{r.title || t("untitled")}</p>}
                  <p className="text-sm text-ink-soft tabular">{formatMoney({ amount: r.price_amount, currency: r.price_currency }, locale) ?? "—"}</p>
                  {showHandler && (
                    <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-ink-soft" title={mayChange ? undefined : t("readOnly")}>
                      <UserRoundCheck size={15} />
                      {r.handler_name ? t("handledBy", { name: r.handler_name }) : t("handledByColleague")}
                    </p>
                  )}
                  {pickAgent && r.owned && assignable && agents.length > 0 && (
                    <label className="mt-1.5 inline-flex items-center gap-1.5 text-sm text-ink-soft">
                      <UserRoundCheck size={15} />
                      <span className="sr-only">{t("listingAgent")}</span>
                      <select className="field h-8 w-auto py-0 text-sm" value={r.agent_user_id ?? ""} disabled={busy === r.id}
                              aria-label={t("listingAgent")} onChange={(e) => void setAgent(r.id, e.target.value)}>
                        <option value="">{t("noAgent")}</option>
                        {agents.map((m) => <option key={m.user_id} value={m.user_id}>{m.display_name ?? m.email}</option>)}
                      </select>
                    </label>
                  )}
                </div>
                <div className="flex gap-4 text-sm text-ink-soft tabular">
                  <span className="inline-flex items-center gap-1" title={t("views")}><Eye size={15} />{r.views ?? 0}</span>
                  <span className="inline-flex items-center gap-1" title={t("kpi.saves")}><Heart size={15} />{r.saves ?? 0}</span>
                  <span className="inline-flex items-center gap-1" title={t("kpi.chats")}><MessageCircle size={15} />{r.conversations ?? 0}</span>
                </div>
                <div className="flex flex-wrap items-center gap-1.5">
                  {mayChange && PUBLIC.includes(r.status) && (
                    <Link href={`/account/listings/${r.id}/promote`} className="chip border-transparent bg-cobalt text-on-cobalt hover:bg-cobalt-strong">
                      <Sparkles size={14} /> {t("promote")}
                    </Link>
                  )}
                  {mayChange && r.sector_key === "jobs" && (
                    <Link href={`/account/listings/${r.id}/applicants`} className="chip border-transparent bg-trust-tint text-trust">
                      <UsersRound size={14} /> {t("applicants", { n: r.applications ?? 0 })}
                    </Link>
                  )}
                  {mayChange && assignable && !["deleted", "sold", "rented"].includes(r.status) && (
                    <Link href={`/account/listings/${r.id}/showcase`} className="chip"><Box size={14} /> {t("showcase")}</Link>
                  )}
                  {mayChange && r.sector_key === "vehicles" && isRent && !["deleted", "sold", "rented", "archived"].includes(r.status) && (
                    <Link href={`/account/listings/${r.id}/car-rental`} className="go-car chip border-transparent bg-book-tint text-book"><KeyRound size={14} /> {t("carRental")}</Link>
                  )}
                  {mayChange && r.sector_key === "real_estate" && isRent && !["deleted", "sold", "rented", "archived"].includes(r.status) && (
                    r.transaction_type === "rent_short"
                      ? <Link href={`/account/listings/${r.id}/stay`} className="go-stay chip border-transparent bg-book-tint text-book"><BedDouble size={14} /> {t("stay")}</Link>
                      : <Link href={`/account/listings/${r.id}/rental`} className="chip"><KeyRound size={14} /> {t("rental")}</Link>
                  )}
                  {mayChange && assignable && !["deleted", "sold", "rented", "expired", "rejected", "archived"].includes(r.status) && (
                    <Link href={`/account/listings/${r.id}/verify`} className="chip"><ShieldCheck size={14} /> {t("verify")}</Link>
                  )}
                  {mayChange && ["active", "under_offer"].includes(r.status) && r.sector_key !== "jobs" && (
                    <Link href={`/account/listings/${r.id}/agent`} className="chip"><Bot size={14} /> {t("agent")}</Link>
                  )}
                  {mayChange && (r.status === "expired" || (r.status === "active" && (left ?? 99) <= 14)) && (
                    <button className="chip border-transparent bg-trust text-white hover:opacity-90" disabled={busy === r.id} onClick={() => void renew(r.id)}>
                      {t("renew")}
                    </button>
                  )}
                  {mayChange && r.status === "rejected" && (
                    <Link href={`/sell?edit=${r.id}`} className="chip border-transparent bg-cobalt text-on-cobalt hover:bg-cobalt-strong">
                      <Pencil size={14} /> {t("actions.fix")}
                    </Link>
                  )}
                  <ActionsMenu
                    busy={busy === r.id}
                    statsOpen={open === r.id}
                    items={[
                      canEdit && r.status !== "rejected" && { key: "edit", icon: <Pencil size={16} />, label: t("actions.edit"), href: `/sell?edit=${r.id}` },
                      mayChange && r.status === "active" && { key: "pause", icon: <Pause size={16} />, label: t("actions.pause"), onSelect: () => void setStatus(r.id, "paused") },
                      mayChange && r.status === "paused" && { key: "resume", icon: <Play size={16} />, label: t("actions.resume"), onSelect: () => void setStatus(r.id, "active") },
                      mayChange && PUBLIC.includes(r.status) && (isRent
                        ? { key: "rented", icon: <KeyRound size={16} />, label: t("actions.markRented"), onSelect: () => void setStatus(r.id, "rented") }
                        : { key: "sold", icon: <CheckCircle2 size={16} />, label: t("actions.markSold"), onSelect: () => void setStatus(r.id, "sold") }),
                      mayChange && r.status === "expired" && { key: "renew", icon: <RotateCcw size={16} />, label: t("renew"), onSelect: () => void renew(r.id) },
                      { key: "stats", icon: <BarChart3 size={16} />, label: open === r.id ? t("actions.hideStats") : t("actions.stats"), onSelect: () => toggleStats(r.id) },
                      mayChange && DELETABLE.includes(r.status) && { key: "delete", icon: <Trash2 size={16} />, label: t("actions.delete"), danger: true, onSelect: () => remove(r) },
                    ]}
                  />
                </div>
              </div>
              {r.status === "rejected" && r.status_reason && (
                <p className="mx-4 mb-3 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger">{t("actions.rejectedBecause", { reason: r.status_reason })}</p>
              )}
              {error?.id === r.id && (
                <p className="mx-4 mb-3 rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{error.text}</p>
              )}
              <Collapse open={open === r.id}>{opened.has(r.id) && <ListingInsights id={r.id} />}</Collapse>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

interface MenuItem {
  key: string; icon: ReactNode; label: string; danger?: boolean; href?: string; onSelect?: () => void;
}

/** The "⋯" button on each listing: every action the owner can take from its current status, nothing else. */
function ActionsMenu({ items, busy, statsOpen }: { items: (MenuItem | false | null | undefined)[]; busy: boolean; statsOpen: boolean }) {
  const t = useTranslations("account");
  const [open, setOpen] = useState(false);
  const pres = usePresence(open);
  const box = useRef<HTMLDivElement>(null);
  const shown = items.filter((i): i is MenuItem => Boolean(i));

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent | KeyboardEvent) => {
      if (e instanceof KeyboardEvent ? e.key === "Escape" : !box.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", close);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", close);
    };
  }, [open]);

  const cls = (danger?: boolean) =>
    `flex w-full items-center gap-2.5 rounded-[var(--radius-control)] px-2.5 py-2 text-start text-sm transition-colors hover:bg-ink/5 ${danger ? "text-danger" : ""}`;
  return (
    <div className="relative" ref={box}>
      <button type="button" className={`btn-icon ${statsOpen ? "bg-ink/5" : ""}`} disabled={busy} aria-haspopup="menu" aria-expanded={open}
              aria-label={t("actions.more")} onClick={() => setOpen((o) => !o)}>
        <MoreHorizontal size={18} />
      </button>
      {pres.mounted && (
        <div role="menu" data-state={pres.state}
             className="motion-pop absolute end-0 top-11 z-40 w-56 rounded-[var(--radius-card)] bg-raised p-1.5 shadow-[var(--shadow-float)] ring-1 ring-line">
          {shown.map((i) => i.href
            ? <Link key={i.key} role="menuitem" href={i.href} className={cls(i.danger)} onClick={() => setOpen(false)}>{i.icon}{i.label}</Link>
            : (
              <button key={i.key} type="button" role="menuitem" className={cls(i.danger)} onClick={() => { setOpen(false); i.onSelect?.(); }}>
                {i.icon}{i.label}
              </button>
            ))}
        </div>
      )}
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
