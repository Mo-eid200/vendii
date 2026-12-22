"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellRing, Bot, BriefcaseBusiness, CheckCheck, Handshake, MessageCircle, Search, Sparkles, Tag } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { usePresence as usePresenceAnim } from "@/lib/motion";
import { disablePush, enablePush, pushState, refreshPush, type PushState } from "@/lib/push";
import { openChatFromLink } from "@/lib/qpip";

interface Notice { id: string; kind: string; title_key: string; params: Record<string, unknown>; link: string | null; read_at: string | null; created_at: string }

const ICON: Record<string, ReactNode> = {
  new_message: <MessageCircle size={17} />, offer_received: <Tag size={17} />, confirm_needed: <Handshake size={17} />,
  saved_search_match: <Search size={17} />, assistant_handoff: <Bot size={17} />, agents_paused: <Bot size={17} />,
  agent_session_done: <Bot size={17} />, questions_waiting: <Bot size={17} />,
  job_shortlisted: <BriefcaseBusiness size={17} />, job_interview: <BriefcaseBusiness size={17} />,
  job_offer: <BriefcaseBusiness size={17} />, job_hired: <BriefcaseBusiness size={17} />,
  job_rejected: <BriefcaseBusiness size={17} />,
};

/** The bell: live badge, a panel that pops open, one tap to read everything. */
export function NotificationBell() {
  const t = useTranslations("notify");
  const th = useTranslations("header");
  const locale = useLocale();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const pres = usePresenceAnim(open);
  const ref = useRef<HTMLDivElement>(null);
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api<{ items: Notice[]; unread: number }>("/v1/notifications", { query: { limit: 30 } }) });
  const unread = q.data?.unread ?? 0;
  const [ring, setRing] = useState(false);
  const prev = useRef(unread);

  useEffect(() => {
    if (unread > prev.current) {
      setRing(true);
      prev.current = unread;
      const x = setTimeout(() => setRing(false), 900);
      return () => clearTimeout(x);
    }
    prev.current = unread;
  }, [unread]);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  async function readAll() {
    await api("/v1/notifications/read", { method: "POST" }).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["notifications"] });
  }
  /** Opening a notification marks it read at once (on screen first, then on the server). */
  function openNotice(n: Notice) {
    setOpen(false);
    if (n.read_at) return;
    qc.setQueryData<{ items: Notice[]; unread: number }>(["notifications"], (d) => d && {
      unread: Math.max(0, d.unread - 1),
      items: d.items.map((x) => (x.id === n.id ? { ...x, read_at: new Date().toISOString() } : x)),
    });
    void api("/v1/notifications/read", { method: "POST", body: { ids: [n.id] } })
      .catch(() => undefined)
      .finally(() => void qc.invalidateQueries({ queryKey: ["notifications"] }));
  }
  const label = (n: Notice) => {
    const key = n.title_key.replace(/^notify\./, "");
    return t.has(key) ? t(key, n.params as Record<string, string>) : th("notificationGeneric");
  };

  return (
    <div className="relative" ref={ref}>
      <button type="button" className="btn-icon relative" aria-label={th("notifications", { count: unread })} aria-expanded={open}
              onClick={() => setOpen((o) => !o)}>
        {ring ? <BellRing size={20} className="bell-ring" /> : <Bell size={20} />}
        {unread > 0 && (
          <span key={unread} className="badge-pop absolute -top-0.5 -end-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-danger px-1 text-[11px] font-bold text-white ring-2 ring-surface tabular">
            {unread > 99 ? "99+" : unread}
          </span>
        )}
      </button>
      {pres.mounted && (
        <div role="dialog" aria-label={th("notificationsTitle")} data-state={pres.state}
             className="motion-pop absolute end-0 top-12 z-40 w-[min(380px,calc(100vw-24px))] overflow-hidden rounded-[var(--radius-card)] bg-raised shadow-[var(--shadow-float)] ring-1 ring-line">
          <div className="flex items-center gap-2 border-b border-line px-4 py-3">
            <p className="me-auto font-bold">{th("notificationsTitle")}</p>
            {unread > 0 && (
              <button type="button" onClick={() => void readAll()} className="inline-flex items-center gap-1 text-sm font-semibold text-cobalt">
                <CheckCheck size={16} /> {th("markAllRead")}
              </button>
            )}
          </div>
          <PushRow />
          <ul className="max-h-[min(70vh,460px)] overflow-y-auto">
            {q.data?.items.length === 0 && (
              <li className="flex flex-col items-center gap-2 px-6 py-10 text-center text-ink-soft"><Sparkles size={22} /> {th("noNotifications")}</li>
            )}
            {q.data?.items.map((n) => (
              <li key={n.id}>
                <Link href={n.link ?? "/account"} onClick={(e) => { openNotice(n); if (openChatFromLink(n.link)) e.preventDefault(); }}
                      className={`flex gap-3 px-4 py-3 transition-colors hover:bg-canvas ${n.read_at ? "" : "bg-cobalt-tint/40"}`}>
                  <span className={`mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${n.read_at ? "bg-canvas text-ink-soft" : "bg-cobalt text-on-cobalt"}`}>
                    {ICON[n.kind] ?? <Bell size={17} />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className={`block text-[15px] leading-snug ${n.read_at ? "text-ink-soft" : "font-semibold"}`}>{label(n)}</span>
                    <span className="text-xs text-ink-faint">{relativeTime(n.created_at, locale)}</span>
                  </span>
                  {!n.read_at && <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-cobalt" />}
                </Link>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

/** Turn on notifications for this device (browser push), or see that they're on or blocked. */
function PushRow() {
  const th = useTranslations("header");
  const [state, setState] = useState<PushState>("unsupported");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    void pushState().then((s) => { setState(s); if (s === "on") void refreshPush(); });
  }, []);
  if (state === "unsupported") return null;
  const toggle = async () => {
    setBusy(true);
    try { setState(state === "on" ? await disablePush() : await enablePush()); } finally { setBusy(false); }
  };
  return (
    <div className={`flex items-center gap-3 border-b border-line px-4 py-2.5 text-sm ${state === "on" ? "" : "bg-signal-tint/60"}`}>
      <BellRing size={16} className="shrink-0 text-cobalt" />
      <span className="flex-1">{state === "on" ? th("pushOn") : state === "denied" ? th("pushBlocked") : th("pushOffer")}</span>
      {state !== "denied" && (
        <button type="button" disabled={busy} onClick={() => void toggle()} className="shrink-0 font-semibold text-cobalt">
          {state === "on" ? th("pushTurnOff") : th("pushTurnOn")}
        </button>
      )}
    </div>
  );
}

/** Messages icon with a live count of conversations that have something unread. */
export function InboxIcon({ label }: { label: string }) {
  const q = useQuery({ queryKey: ["inbox", "badge"], queryFn: () => api<{ unread_count: number }[]>("/v1/conversations", { query: { limit: 50, filter: "unread" } }) });
  const n = q.data?.length ?? 0;
  return (
    <Link href="/inbox" className="btn-icon relative" aria-label={label}>
      <MessageCircle size={20} />
      {n > 0 && (
        <span key={n} className="badge-pop absolute -top-0.5 -end-0.5 flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-cobalt px-1 text-[11px] font-bold text-on-cobalt ring-2 ring-surface tabular">{n}</span>
      )}
    </Link>
  );
}
