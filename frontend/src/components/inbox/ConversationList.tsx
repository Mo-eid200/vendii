"use client";

import { useQuery } from "@tanstack/react-query";
import { BellOff, Bot, MessageSquareText, Pin, Search, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useDeferredValue, useState } from "react";
import { Avatar } from "@/components/Avatar";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { usePresence, usePresenceFor, useTyping } from "@/lib/live";
import type { Conversation } from "@/lib/types";
import { listTime } from "./time";
import { Ticks, TypingDots } from "./bits";

export const FILTERS = ["all", "unread", "agent", "pinned", "listings", "deals", "archived"] as const;
export type Filter = (typeof FILTERS)[number];

interface Hit { id: string; conversation_id: string; snippet: string; created_at: string; title: string | null }

/** Left pane: search (people, listings and message text), filter chips, and conversations that update live. */
export function ConversationList({ me, active }: { me: string; active: string | null }) {
  const t = useTranslations("inbox");
  const [filter, setFilter] = useState<Filter>("all");
  const [text, setText] = useState("");
  const q = useDeferredValue(text.trim());
  const list = useQuery({
    queryKey: ["inbox", filter, q],
    queryFn: () => api<Conversation[]>("/v1/conversations", { query: { filter, q: q || undefined, limit: 60 } }),
    placeholderData: (prev) => prev,
  });
  const hits = useQuery({
    queryKey: ["message-search", q],
    enabled: q.length >= 2,
    queryFn: () => api<Hit[]>("/v1/messages/search", { query: { q } }),
  });
  usePresenceFor((list.data ?? []).flatMap((c) => (c.others ?? []).map((o) => o.account_id)));

  return (
    <div className="flex min-h-0 flex-col">
      <div className="space-y-3 border-b border-line p-3">
        <label className="relative block">
          <span className="sr-only">{t("search")}</span>
          <Search size={17} className="pointer-events-none absolute start-3.5 top-1/2 -translate-y-1/2 text-ink-faint" />
          <input className="field h-11 ps-10 pe-9" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("search")} type="search" />
          {text && (
            <button type="button" onClick={() => setText("")} aria-label={t("clearSearch")}
                    className="absolute end-2.5 top-1/2 -translate-y-1/2 rounded-full p-1 text-ink-faint hover:text-ink"><X size={15} /></button>
          )}
        </label>
        <div role="tablist" aria-label={t("filters")} className="scroller -mx-3 gap-1.5 px-3">
          {FILTERS.map((f) => (
            <button key={f} role="tab" aria-selected={filter === f} type="button" onClick={() => setFilter(f)}
                    className={`h-8 shrink-0 rounded-full px-3 text-sm font-semibold transition-[background-color,color,transform] duration-[var(--d-base)] active:scale-95 ${
                      filter === f ? "bg-ink text-on-ink" : "bg-canvas text-ink-soft hover:text-ink"}`}>
              {t(`filter.${f}`)}
            </button>
          ))}
        </div>
      </div>
      <ul className="min-h-0 flex-1 overflow-y-auto" aria-busy={list.isFetching}>
        {list.isLoading && Array.from({ length: 6 }, (_, i) => (
          <li key={i} className="flex gap-3 px-4 py-3"><span className="skeleton h-12 w-12 rounded-full" /><span className="flex-1 space-y-2 py-1"><span className="skeleton block h-4 w-1/2" /><span className="skeleton block h-3.5 w-4/5" /></span></li>
        ))}
        {list.data?.length === 0 && (
          <li className="flex flex-col items-center gap-2 px-6 py-14 text-center text-ink-soft">
            <MessageSquareText size={26} /> {q ? t("noMatches") : filter === "all" ? t("empty") : t("emptyFilter")}
          </li>
        )}
        {list.data?.map((c) => <Row key={c.id} c={c} me={me} active={active === c.id} />)}
        {q.length >= 2 && (hits.data?.length ?? 0) > 0 && (
          <li className="px-4 pb-1 pt-4 text-xs font-semibold text-ink-faint">{t("inMessages")}</li>
        )}
        {q.length >= 2 && hits.data?.map((h) => <HitRow key={h.id} h={h} />)}
      </ul>
    </div>
  );
}

function Row({ c, me, active }: { c: Conversation; me: string; active: boolean }) {
  const t = useTranslations("inbox");
  const locale = useLocale();
  const other = c.others?.[0];
  const p = usePresence(other?.account_id);
  const typing = useTyping(c.id).length > 0;
  const mine = c.last_sender_account_id === me;
  const muted = c.muted_until && new Date(c.muted_until) > new Date();
  return (
    <li>
      <Link href={`/inbox?c=${c.id}`} scroll={false} aria-current={active ? "true" : undefined}
            className={`relative flex gap-3 px-4 py-3 transition-colors duration-[var(--d-fast)] ${active ? "bg-cobalt-tint" : "hover:bg-canvas"}`}>
        {active && <span aria-hidden className="absolute inset-y-2 start-0 w-1 rounded-e-full bg-cobalt" />}
        <Avatar name={other?.name ?? "?"} type={other?.kind === "organization" ? "company" : null}
                images={other?.picture ? { small: other.picture } : null} size="md" status={p?.status} />
        <span className="min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className={`truncate ${c.unread_count ? "font-bold" : "font-semibold"}`}>{other?.name ?? "—"}</span>
            {c.pinned && <Pin size={13} className="shrink-0 rotate-45 text-ink-faint" aria-label={t("pinned")} />}
            {muted && <BellOff size={13} className="shrink-0 text-ink-faint" aria-label={t("muted")} />}
            {c.last_message_at && (
              <span className={`ms-auto shrink-0 text-xs tabular ${c.unread_count ? "font-semibold text-cobalt" : "text-ink-faint"}`}>
                {listTime(c.last_message_at, locale, t("yesterday"))}
              </span>
            )}
          </span>
          {c.title && <span className="block truncate text-xs text-ink-faint">{c.title}</span>}
          <span className="mt-0.5 flex items-center gap-1.5">
            {typing ? (
              <span className="flex items-center gap-1.5 text-sm font-semibold text-cobalt">{t("typing")} <TypingDots /></span>
            ) : (
              <>
                {mine && c.last_message_id && <Ticks id={c.last_message_id} read={c.peer_read_id} delivered={c.peer_delivered_id} />}
                {c.last_sent_by === "agent" && <Bot size={14} className="shrink-0 text-cobalt" aria-label={t("byAssistant")} />}
                <span className={`min-w-0 flex-1 truncate text-sm ${c.unread_count ? "text-ink" : "text-ink-soft"}`}>
                  {c.last_message_preview === "🤝" ? `🤝 ${t("system.dealAgreedShort")}` : c.last_message_preview}
                </span>
              </>
            )}
            {c.agents_talking && <span className="shrink-0 rounded-full bg-cobalt-tint px-1.5 text-[11px] font-semibold text-cobalt">{t("assistantsTalking")}</span>}
            {c.unread_count > 0 && (
              <span key={c.unread_count} className="badge-pop shrink-0 rounded-full bg-cobalt px-1.5 text-xs font-bold leading-5 text-on-cobalt tabular">{c.unread_count}</span>
            )}
          </span>
        </span>
      </Link>
    </li>
  );
}

function HitRow({ h }: { h: Hit }) {
  const locale = useLocale();
  const t = useTranslations("inbox");
  const parts = h.snippet.split(/(<<|>>)/);
  let on = false;
  return (
    <li>
      <Link href={`/inbox?c=${h.conversation_id}&m=${h.id}`} scroll={false} className="block px-4 py-2.5 hover:bg-canvas">
        <span className="flex items-baseline gap-2 text-xs text-ink-faint">
          <span className="truncate">{h.title}</span><span className="ms-auto shrink-0">{listTime(h.created_at, locale, t("yesterday"))}</span>
        </span>
        <span className="line-clamp-2 text-sm">
          {parts.map((p, i) => {
            if (p === "<<") { on = true; return null; }
            if (p === ">>") { on = false; return null; }
            return on ? <mark key={i} className="rounded bg-signal/40 px-0.5 text-ink">{p}</mark> : <span key={i}>{p}</span>;
          })}
        </span>
      </Link>
    </li>
  );
}
