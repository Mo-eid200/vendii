"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BarChart3, ChevronDown, Eye, Handshake, Loader2, MessageCircle, Phone, Radio, Send, UserRoundX } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { Avatar } from "@/components/Avatar";
import { Link, useRouter } from "@/i18n/routing";
import { isSeller } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import { useWorkspace } from "@/lib/workspace";

const PERIODS = ["7d", "30d", "90d", "365d"] as const;
type Period = (typeof PERIODS)[number];
const STATES = ["live", "closed", "open"] as const;
type ListState = (typeof STATES)[number];

interface Counts {
  posted: number; live: number; in_review: number; drafts: number; stopped: number; sold: number; rented: number;
  views: number; messages: number; calls: number; offers: number;
}
interface Person extends Counts {
  user_id: string; role: string | null; title: string | null; left_team: boolean;
  display_name: string | null; handle: string | null; avatar: string | null;
}
interface Board { period: Period; since: string; can_manage: boolean; people: Person[]; totals: Counts }
interface MemberListing {
  id: string; public_code: string; title: string; status: string; price_amount: number | null; price_currency: string | null;
  created_at: string; published_at: string | null; views: number; messages: number; calls: number; closed_at: string | null;
  thumb: string | null;
}

/**
 * Who on the team posted what, what is live, what sold or rented, and how buyers answered, for the chosen period.
 * Each listing counts for the colleague handling it (assigned, else whoever posted it). Managers see everyone and can
 * hand a listing to another colleague; an agent sees their own line.
 */
export default function PerformancePage() {
  const t = useTranslations("business.performance");
  const ws = useWorkspace();
  const router = useRouter();
  const [period, setPeriod] = useState<Period>("30d");
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["team-performance", ws.business?.account_id, period],
    queryFn: () => api<Board>("/v1/business/performance", { query: { period } }),
    enabled: ws.mode === "business" && isSeller(ws.business?.role),
  });

  useEffect(() => {
    if (ws.ready && (ws.mode !== "business" || !isSeller(ws.business?.role))) router.replace("/account/business");
  }, [ws.ready, ws.mode, ws.business?.role, router]);

  const board = q.data;
  const colleagues = (board?.people ?? []).filter((p) => !p.left_team && isSeller(p.role));

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="flex items-center gap-2 text-[28px] font-bold leading-tight"><BarChart3 size={24} className="text-cobalt" /> {t("title")}</h1>
          <p className="text-sm text-ink-soft">{board && !board.can_manage ? t("introOwn") : t("intro")}</p>
        </div>
        <div role="tablist" aria-label={t("period")} className="flex gap-1 rounded-full bg-ink/5 p-1">
          {PERIODS.map((p) => (
            <button key={p} type="button" role="tab" aria-selected={period === p} onClick={() => setPeriod(p)}
                    className={`h-9 rounded-full px-4 text-sm font-semibold transition ${period === p ? "bg-surface text-ink shadow-sm" : "text-ink-soft hover:text-ink"}`}>
              {t(`periods.${p}`)}
            </button>
          ))}
        </div>
      </header>

      {q.isError && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{t("loadFailed")}</p>}
      {!board ? (
        <div className="space-y-3"><div className="skeleton h-24" /><div className="skeleton h-20" /><div className="skeleton h-20" /></div>
      ) : (
        <>
          <Totals totals={board.totals} />
          {board.people.length === 0 ? (
            <div className="panel p-8 text-center">
              <p className="font-semibold">{t("emptyTitle")}</p>
              <p className="mt-1 text-sm text-ink-soft">{t("emptyBody")}</p>
              <Link href="/sell" className="btn-primary mt-4 inline-flex">{t("post")}</Link>
            </div>
          ) : (
            <ul className="space-y-3">
              {board.people.map((p) => (
                <li key={p.user_id}>
                  <PersonRow person={p} expanded={open === p.user_id} onToggle={() => setOpen(open === p.user_id ? null : p.user_id)}
                             canManage={board.can_manage} colleagues={colleagues} period={period} />
                </li>
              ))}
            </ul>
          )}
          {board.can_manage && <p className="text-[13px] text-ink-faint">{t("howCounted")}</p>}
        </>
      )}
    </div>
  );
}

function Totals({ totals }: { totals: Counts }) {
  const t = useTranslations("business.performance");
  const f = useFormatter();
  const cells: { key: string; value: number; icon: typeof Eye }[] = [
    { key: "posted", value: totals.posted, icon: Send },
    { key: "live", value: totals.live, icon: Radio },
    { key: "closed", value: totals.sold + totals.rented, icon: Handshake },
    { key: "views", value: totals.views, icon: Eye },
    { key: "messages", value: totals.messages, icon: MessageCircle },
    { key: "calls", value: totals.calls, icon: Phone },
  ];
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
      {cells.map(({ key, value, icon: Icon }) => (
        <div key={key} className="panel p-4">
          <p className="flex items-center gap-1.5 text-[13px] text-ink-soft"><Icon size={14} /> {t(`metrics.${key}`)}</p>
          <p className="mt-1 text-2xl font-bold tabular">{f.number(value)}</p>
        </div>
      ))}
    </div>
  );
}

function PersonRow({ person: p, expanded, onToggle, canManage, colleagues, period }: {
  person: Person; expanded: boolean; onToggle(): void; canManage: boolean; colleagues: Person[]; period: Period;
}) {
  const t = useTranslations("business");
  const tp = useTranslations("business.performance");
  const f = useFormatter();
  const name = p.display_name ?? tp("unnamed");
  const sub = [p.role && !p.left_team ? t(`roles.${p.role}`) : null, p.title].filter(Boolean).join(" · ");
  const stats: { key: string; value: number }[] = [
    { key: "posted", value: p.posted },
    { key: "live", value: p.live },
    { key: "closed", value: p.sold + p.rented },
    { key: "views", value: p.views },
    { key: "messages", value: p.messages },
    { key: "calls", value: p.calls },
  ];
  return (
    <div className={`panel overflow-hidden ${p.left_team ? "border-dashed" : ""}`}>
      <button type="button" onClick={onToggle} aria-expanded={expanded}
              className="flex w-full flex-wrap items-center gap-x-4 gap-y-3 p-4 text-start hover:bg-ink/[0.02]">
        <span className="flex min-w-[200px] flex-1 items-center gap-3">
          <Avatar name={name} images={{ small: mediaUrl(p.avatar) ?? undefined }} size="sm" />
          <span className="min-w-0">
            <span className="block truncate font-semibold">{name}</span>
            <span className="flex items-center gap-1.5 text-[13px] text-ink-soft">
              {p.left_team ? <><UserRoundX size={13} /> {tp("leftTeam")}</> : sub}
            </span>
          </span>
        </span>
        <span className="grid grid-cols-3 gap-x-5 gap-y-1 sm:grid-cols-6">
          {stats.map((s) => (
            <span key={s.key} className="text-center">
              <span className="block text-lg font-bold tabular leading-tight">{f.number(s.value)}</span>
              <span className="block text-[11px] uppercase tracking-wide text-ink-faint">{tp(`metrics.${s.key}`)}</span>
            </span>
          ))}
        </span>
        <ChevronDown size={18} className={`shrink-0 text-ink-soft transition-transform ${expanded ? "rotate-180" : ""}`} />
      </button>
      {expanded && (
        <div className="border-t border-line bg-canvas/40 p-4">
          {(p.in_review > 0 || p.drafts > 0 || p.stopped > 0) && (
            <p className="mb-3 text-[13px] text-ink-soft">
              {tp("waiting", { review: p.in_review, drafts: p.drafts, stopped: p.stopped })}
            </p>
          )}
          <MemberListings userId={p.user_id} canManage={canManage} colleagues={colleagues} period={period} />
        </div>
      )}
    </div>
  );
}

function MemberListings({ userId, canManage, colleagues, period }: {
  userId: string; canManage: boolean; colleagues: Person[]; period: Period;
}) {
  const t = useTranslations("business.performance");
  const ts = useTranslations("account.status");
  const f = useFormatter();
  const locale = useLocale();
  const ws = useWorkspace();
  const qc = useQueryClient();
  const [state, setState] = useState<ListState>("live");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const key = ["team-member-listings", ws.business?.account_id, userId, state];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<{ items: MemberListing[] }>(`/v1/business/performance/${userId}/listings`, { query: { state } }),
  });

  async function handOver(listingId: string, to: string) {
    setBusy(listingId);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/assignee`, { method: "PUT", body: { user_id: to } });
      await Promise.all([
        qc.invalidateQueries({ queryKey: ["team-member-listings", ws.business?.account_id] }),
        qc.invalidateQueries({ queryKey: ["team-performance", ws.business?.account_id, period] }),
      ]);
    } catch (err) {
      setError(err instanceof ApiError && err.problem.code === "bad_assignee" ? t("badAssignee")
        : err instanceof ApiError ? err.problem.title : t("loadFailed"));
    } finally {
      setBusy(null);
    }
  }

  const items = q.data?.items ?? [];
  const others = colleagues.filter((c) => c.user_id !== userId);
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        {STATES.map((s) => (
          <button key={s} type="button" onClick={() => setState(s)} aria-pressed={state === s}
                  className={`chip h-8 ${state === s ? "chip-on" : ""}`}>{t(`states.${s}`)}</button>
        ))}
      </div>
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      {q.isLoading ? <div className="skeleton h-16" /> : items.length === 0 ? (
        <p className="py-3 text-sm text-ink-soft">{t(`none.${state}`)}</p>
      ) : (
        <ul className="divide-y divide-line rounded-[var(--radius-control)] border border-line bg-surface">
          {items.map((l) => (
            <li key={l.id} className="flex flex-wrap items-center gap-3 p-3">
              {l.thumb
                // eslint-disable-next-line @next/next/no-img-element -- square variant made by the media worker
                ? <img src={mediaUrl(l.thumb) ?? ""} alt="" width={44} height={44} className="h-11 w-11 rounded-lg object-cover" loading="lazy" />
                : <span className="h-11 w-11 rounded-lg bg-ink/5" aria-hidden />}
              <span className="min-w-[160px] flex-1">
                <Link href={`/l/${l.public_code}`} className="line-clamp-1 font-semibold hover:underline">{l.title || t("untitled")}</Link>
                <span className="flex flex-wrap items-center gap-x-3 text-[13px] text-ink-soft">
                  <span>{ts.has(l.status) ? ts(l.status) : l.status}</span>
                  {formatMoney({ amount: l.price_amount, currency: l.price_currency }, locale) && (
                    <span className="tabular">{formatMoney({ amount: l.price_amount, currency: l.price_currency }, locale)}</span>
                  )}
                  <span className="inline-flex items-center gap-1"><Eye size={12} /> {f.number(l.views)}</span>
                  <span className="inline-flex items-center gap-1"><MessageCircle size={12} /> {f.number(l.messages)}</span>
                  <span className="inline-flex items-center gap-1"><Phone size={12} /> {f.number(l.calls)}</span>
                  {l.closed_at && <span>{t("closedOn", { date: f.dateTime(new Date(l.closed_at), { dateStyle: "medium" }) })}</span>}
                </span>
              </span>
              {canManage && others.length > 0 && (
                <label className="flex items-center gap-2 text-[13px] text-ink-soft">
                  {busy === l.id && <Loader2 size={14} className="animate-spin" />}
                  <span className="sr-only sm:not-sr-only">{t("handOver")}</span>
                  <select className="field h-9 w-auto py-0 text-sm" value="" disabled={busy !== null}
                          onChange={(e) => e.target.value && void handOver(l.id, e.target.value)}>
                    <option value="">{t("pickColleague")}</option>
                    {others.map((c) => <option key={c.user_id} value={c.user_id}>{c.display_name ?? t("unnamed")}</option>)}
                  </select>
                </label>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
