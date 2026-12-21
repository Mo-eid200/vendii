"use client";

import { useInfiniteQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive, ArrowDown, ArrowLeft, BellOff, BellRing, Bot, EllipsisVertical, Handshake, Home, MessagesSquare, Pause, Pin, PinOff, Play,
  ShieldAlert, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { Fragment, useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Avatar } from "@/components/Avatar";
import { Link } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { formatMoney, intlLocale } from "@/lib/format";
import { setViewing, usePresence, usePresenceFor, useTyping } from "@/lib/live";
import { uploadMedia } from "@/lib/media";
import { usePresence as usePresenceAnim } from "@/lib/motion";
import { play } from "@/lib/sound";
import type { Message, ThreadPage } from "@/lib/types";
import { ListingBar, MessageMedia } from "./Attachments";
import { Ticks, TypingDots } from "./bits";
import { Composer, type Outgoing } from "./Composer";
import { clock, dayLabel, daysAgo, fullStamp } from "./time";

const GROUP_MS = 5 * 60_000;

export function Thread({ conversationId, me, focusMessage }: { conversationId: string; me: string; focusMessage?: string | null }) {
  const t = useTranslations("inbox");
  const tc = useTranslations("inboxClosed");
  const locale = useLocale();
  const qc = useQueryClient();
  const [outbox, setOutbox] = useState<Message[]>([]);
  const scroller = useRef<HTMLDivElement>(null);
  const topSentinel = useRef<HTMLDivElement>(null);
  const [atBottom, setAtBottom] = useState(true);
  const [fresh, setFresh] = useState(0);
  const prevHeight = useRef<number | null>(null);

  const history = useInfiniteQuery({
    queryKey: ["messages", conversationId],
    queryFn: ({ pageParam }) =>
      api<ThreadPage>(`/v1/conversations/${conversationId}/messages`, { query: { before: pageParam ?? undefined, limit: 50 } }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_before,
  });
  const head = history.data?.pages[0];
  const other = head?.participants[0];
  usePresenceFor(other ? [other.account_id] : []);
  const presence = usePresence(other?.account_id);
  const typing = useTyping(conversationId).length > 0;

  const messages = useMemo(() => [...(history.data?.pages.flatMap((p) => p.items) ?? [])].reverse(), [history.data]);
  const shown = useMemo(
    () => [...messages, ...outbox.filter((o) => !messages.some((m) => m.client_message_id === o.client_message_id))],
    [messages, outbox],
  );
  const newest = messages.at(-1);
  const readPtr = head?.peer_read_id ?? null;
  const deliveredPtr = head?.peer_delivered_id ?? null;

  useEffect(() => {
    setViewing(conversationId);
    return () => setViewing(null);
  }, [conversationId]);

  // Stay pinned to the bottom when new messages arrive, unless the person scrolled up to read.
  useLayoutEffect(() => {
    const el = scroller.current;
    if (!el) return;
    if (prevHeight.current !== null) { // older page prepended: keep the reading position still
      el.scrollTop += el.scrollHeight - prevHeight.current;
      prevHeight.current = null;
      return;
    }
    if (atBottom) el.scrollTo({ top: el.scrollHeight, behavior: messages.length > 50 || !newest ? "auto" : "smooth" });
    else setFresh((n) => n + 1);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when the list grows
  }, [shown.length]);

  useEffect(() => { // first paint: jump to bottom, or to the message opened from search
    const el = scroller.current;
    if (!el || !history.data) return;
    if (focusMessage) {
      const target = el.querySelector<HTMLElement>(`[data-mid="${focusMessage}"]`);
      if (target) { target.scrollIntoView({ block: "center" }); target.classList.add("flash"); return; }
    }
    el.scrollTop = el.scrollHeight;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [Boolean(history.data), focusMessage]);

  // Older messages load as you scroll up.
  useEffect(() => {
    const el = topSentinel.current;
    if (!el) return;
    const io = new IntersectionObserver(([e]) => {
      if (e?.isIntersecting && history.hasNextPage && !history.isFetchingNextPage) {
        prevHeight.current = scroller.current?.scrollHeight ?? null;
        void history.fetchNextPage();
      }
    }, { root: scroller.current, rootMargin: "200px 0px 0px 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, [history]);

  // Seen: only when the newest message is actually on screen and the tab is visible.
  useEffect(() => {
    if (!newest || newest.sender_account_id === me || !atBottom || document.hidden) return;
    void api(`/v1/conversations/${conversationId}/read`, { method: "POST", query: { message_id: newest.id } })
      .then(() => qc.invalidateQueries({ queryKey: ["inbox"] })).catch(() => undefined);
  }, [conversationId, newest, atBottom, me, qc]);

  const onScroll = () => {
    const el = scroller.current;
    if (!el) return;
    const bottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    setAtBottom(bottom);
    if (bottom) setFresh(0);
  };
  const toBottom = () => scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" });

  // What failed to send, so "Retry" can send exactly the same thing again (files included).
  const outgoing = useRef(new Map<string, Outgoing>());

  const send = useCallback(async (out: Outgoing, retry?: Message) => {
    const cmid = retry?.client_message_id ?? newClientId();
    outgoing.current.set(cmid, out);
    const preview = out.kind === "image" ? URL.createObjectURL(out.files[0]!) : out.kind === "voice" ? URL.createObjectURL(out.blob) : null;
    const pending: Message = {
      id: retry?.id ?? `tmp-${Date.now()}`, conversation_id: conversationId, sender_account_id: me, sent_by: "human", kind: out.kind,
      body: out.kind === "text" ? out.body : "body" in out ? out.body ?? null : null,
      payload: out.kind === "location" ? { lat: out.lat, lng: out.lng } : out.kind === "voice" ? { duration_ms: out.durationMs }
        : out.kind === "document" ? { file_name: out.files.map((f) => f.name).join(", ") } : {},
      risk_flags: [], client_message_id: cmid, created_at: retry?.created_at ?? new Date().toISOString(), pending: true,
      localPreview: preview, attachments: [] };
    setOutbox((o) => [...o.filter((m) => m.client_message_id !== cmid), pending]);
    setAtBottom(true);
    try {
      let attachment_ids: string[] = [];
      if (out.kind === "image" || out.kind === "document") {
        attachment_ids = (await Promise.all(out.files.map((f) =>
          uploadMedia(f, out.kind === "image" ? "image" : "document", f.type || "application/octet-stream", api)))).map((r) => r.asset_id);
      } else if (out.kind === "voice") {
        attachment_ids = [(await uploadMedia(out.blob, "audio", out.mime, api)).asset_id];
      }
      await api(`/v1/conversations/${conversationId}/messages`, {
        method: "POST",
        body: { kind: out.kind, body: pending.body, payload: pending.payload, attachment_ids, client_message_id: cmid },
      });
      play("sent");
      await qc.invalidateQueries({ queryKey: ["messages", conversationId] });
      void qc.invalidateQueries({ queryKey: ["inbox"] });
      setOutbox((o) => o.filter((m) => m.client_message_id !== cmid));
      outgoing.current.delete(cmid);
      if (preview) setTimeout(() => URL.revokeObjectURL(preview), 30_000);
    } catch {
      setOutbox((o) => o.map((m) => (m.client_message_id === cmid ? { ...m, pending: false, failed: true } : m)));
    }
  }, [conversationId, me, qc]);

  const retry = useCallback((m: Message) => {
    const out = m.client_message_id ? outgoing.current.get(m.client_message_id) : undefined;
    void send(out ?? { kind: "text", body: m.body ?? "" }, m);
  }, [send]);

  // A buyer opening a fresh listing chat gets one-tap openers.
  const iAmBuyer = head?.participants.some((p) => p.role === "seller" || p.role === "broker") ?? false;
  const saidSomething = shown.some((m) => m.sender_account_id === me);
  const suggestions = head?.listing && iAmBuyer && !saidSomething
    ? [t("quick.available"), t("quick.visit"), t("quick.price"), t("quick.details")] : [];

  const statusLine = typing ? null : presence?.status === "offline" || !presence
    ? (presence?.last_seen_at ? lastSeen(presence.last_seen_at, locale, t) : null)
    : t(`presence.${presence.status}`);

  return (
    <section className="flex min-h-0 flex-col bg-canvas/40" aria-label={other?.display_name ?? t("title")}>
      <header className="flex items-center gap-3 border-b border-line bg-surface/90 px-3 py-2.5 backdrop-blur-md sm:px-4">
        <Link href="/inbox" scroll={false} className="btn-icon md:hidden" aria-label={t("back")}><ArrowLeft size={20} className="rtl:rotate-180" /></Link>
        {other ? (
          <>
            <Avatar name={other.display_name} images={other.picture ? { small: other.picture } : null}
                    type={other.kind === "organization" ? "company" : null} size="sm" status={presence?.status} />
            <div className="min-w-0 flex-1">
              <p className="flex items-center gap-1.5 truncate font-bold">
                {other.handle ? <Link href={`/u/${other.handle}`} className="truncate hover:underline">{other.display_name}</Link> : other.display_name}
                {presence?.status_emoji && <span title={presence.status_text ?? undefined}>{presence.status_emoji}</span>}
              </p>
              <p className="h-5 truncate text-sm text-ink-soft" aria-live="polite">
                {typing ? <span className="inline-flex items-center gap-1.5 font-semibold text-cobalt">{t("typing")} <TypingDots /></span>
                  : <>{statusLine}{presence?.status_text && statusLine ? " — " : ""}{presence?.status_text}</>}
              </p>
            </div>
          </>
        ) : <div className="flex-1"><span className="skeleton block h-5 w-40" /></div>}
        {head && <ThreadMenu conversationId={conversationId} page={head} otherName={other?.display_name ?? ""} />}
      </header>
      {head?.listing && <ListingBar listing={head.listing} locale={locale} />}

      <div ref={scroller} onScroll={onScroll} className="relative min-h-0 flex-1 overflow-y-auto px-3 py-4 sm:px-6">
        <div ref={topSentinel} />
        {history.isFetchingNextPage && <div className="mx-auto mb-3 h-1 w-16 overflow-hidden rounded-full"><div className="skeleton h-full w-full" /></div>}
        {history.isLoading && <ThreadSkeleton />}
        <ol className="space-y-0.5">
          {shown.map((m, i) => {
            const prev = shown[i - 1];
            const next = shown[i + 1];
            const newDay = !prev || daysAgo(prev.created_at) !== daysAgo(m.created_at);
            const first = newDay || !prev || prev.sender_account_id !== m.sender_account_id || prev.sent_by !== m.sent_by
              || +new Date(m.created_at) - +new Date(prev.created_at) > GROUP_MS;
            const last = !next || next.sender_account_id !== m.sender_account_id || next.sent_by !== m.sent_by
              || daysAgo(next.created_at) !== daysAgo(m.created_at) || +new Date(next.created_at) - +new Date(m.created_at) > GROUP_MS;
            return (
              <Fragment key={m.client_message_id ?? m.id}>
                {newDay && (
                  <li className="sticky top-0 z-10 flex justify-center py-3" aria-label={dayLabel(m.created_at, locale, t("today"), t("yesterday"))}>
                    <span className="rounded-full bg-surface/90 px-3 py-1 text-xs font-semibold text-ink-soft shadow-[var(--shadow-card)] ring-1 ring-line backdrop-blur">
                      {dayLabel(m.created_at, locale, t("today"), t("yesterday"))}
                    </span>
                  </li>
                )}
                {m.sent_by === "system" ? <SystemLine m={m} /> : (
                  <Bubble m={m} mine={m.sender_account_id === me} first={first} last={last} read={readPtr} delivered={deliveredPtr}
                          animate={i >= shown.length - 3} onRetry={() => retry(m)} />
                )}
              </Fragment>
            );
          })}
        </ol>
        {typing && (
          <div className="bubble-in mt-2 inline-flex items-center gap-2 rounded-2xl rounded-es-md bg-surface px-4 py-3 text-ink-soft shadow-[var(--shadow-card)]">
            <TypingDots />
          </div>
        )}
      </div>

      <div className="relative">
        {!atBottom && (
          <button type="button" onClick={toBottom} aria-label={t("jumpToLatest")}
                  className="appear absolute -top-14 end-4 flex h-10 items-center gap-1.5 rounded-full bg-surface px-3 text-sm font-semibold shadow-[var(--shadow-float)] ring-1 ring-line">
            {fresh > 0 && <span className="rounded-full bg-cobalt px-1.5 text-xs text-on-cobalt tabular">{fresh}</span>}
            <ArrowDown size={17} />
          </button>
        )}
        {head?.my_agent?.enabled && (
          <AssistantStrip conversationId={conversationId} paused={head.agent_paused} name={head.my_agent.name} mode={head.my_agent.mode} />
        )}
        {head?.closed ? (
          <p role="status" className="border-t border-line bg-canvas px-4 py-3 text-center text-sm text-ink-soft">
            {head.closed === "sold" ? tc("closedSold") : tc("closed")}
          </p>
        ) : (
          <Composer conversationId={conversationId} onSend={(o) => void send(o)} suggestions={suggestions} />
        )}
      </div>
    </section>
  );
}

function lastSeen(iso: string, locale: string, t: ReturnType<typeof useTranslations>): string {
  const d = daysAgo(iso);
  const time = clock(iso, locale);
  if (d <= 0) return t("lastSeen.today", { time });
  if (d === 1) return t("lastSeen.yesterday", { time });
  return t("lastSeen.date", { date: new Intl.DateTimeFormat(intlLocale(locale), { day: "numeric", month: "short" }).format(new Date(iso)) });
}

/** A line from VENDII itself, centred in the chat: today, "price agreed, the rest is yours to arrange". */
function SystemLine({ m }: { m: Message }) {
  const t = useTranslations("inbox");
  const locale = useLocale();
  const p = m.payload ?? {};
  if (p.event !== "deal_agreed") return null;
  const amount = typeof p.amount === "number" && typeof p.currency === "string"
    ? formatMoney({ amount: p.amount, currency: p.currency }, locale) ?? "" : "";
  return (
    <li className="my-4 flex justify-center">
      <div className="max-w-md rounded-[var(--radius-card)] bg-trust-tint px-4 py-3 text-center text-sm ring-1 ring-trust/30">
        <p className="flex items-center justify-center gap-1.5 font-bold text-trust"><Handshake size={16} /> {t("system.dealAgreed", { amount })}</p>
        <p className="mt-1 text-ink-soft">{t("system.dealAgreedBody")}</p>
        {typeof p.negotiation_id === "string" && (
          <Link href={`/account/deals/${p.negotiation_id}`} className="mt-2 inline-block font-semibold text-cobalt hover:underline">
            {t("system.openDeal")}
          </Link>
        )}
      </div>
    </li>
  );
}

function Bubble({ m, mine, first, last, read, delivered, animate, onRetry }: {
  m: Message; mine: boolean; first: boolean; last: boolean; read: string | null; delivered: string | null; animate: boolean; onRetry(): void;
}) {
  const [original, setOriginal] = useState(false);
  const t = useTranslations("inbox");
  const locale = useLocale();
  const agent = m.sent_by === "agent";
  const media = ["image", "voice", "document", "location"].includes(m.kind);
  const warn = !mine ? m.risk_flags.filter((f) => f !== "contact_shared" && f !== "external_link") : [];
  const corner = mine ? (last ? "rounded-ee-md" : "") : (last ? "rounded-es-md" : "");
  const tone = mine
    ? agent ? "bg-cobalt/85 text-on-cobalt ring-1 ring-inset ring-white/20" : "bg-cobalt text-on-cobalt"
    : agent ? "bg-surface ring-1 ring-cobalt/35" : "bg-surface";
  return (
    <li data-mid={m.id} className={`flex flex-col ${mine ? "items-end" : "items-start"} ${first ? "mt-3" : ""} ${animate ? "bubble-in" : ""}`}>
      {agent && first && (
        <span className={`mb-1 inline-flex items-center gap-1 px-1 text-xs font-semibold text-cobalt ${mine ? "flex-row-reverse" : ""}`}>
          <Bot size={13} /> {t("assistantOf", { name: m.payload?.agent_name ?? t("assistant") })}
          {m.payload?.session_id && <span className="font-normal text-ink-faint">· {t("assistantsConversation")}</span>}
        </span>
      )}
      <div className={`group relative max-w-[min(78%,560px)] rounded-2xl shadow-[var(--shadow-card)] ${media ? "p-1.5 pb-1" : "px-3.5 pb-1.5 pt-2"} ${tone} ${corner} ${m.pending ? "opacity-75" : ""}`}>
        {!m.deleted && media && <MessageMedia m={m} mine={mine} />}
        {m.deleted ? <p className="italic opacity-70">{t("deleted")}</p>
          : m.body ? <p key={original ? "o" : "t"} className={`whitespace-pre-wrap break-words text-[15px] leading-relaxed ${media ? "px-2 pt-1.5" : ""} ${m.translation ? "motion-fade" : ""}`} dir="auto">
              {m.translation && !original ? m.translation : m.body}
            </p> : null}
        <span className={`float-end -mb-0.5 ms-3 mt-1 inline-flex translate-y-0.5 items-center gap-1 text-[11px] tabular ${media ? "px-1.5" : ""} ${mine ? "text-on-cobalt/75" : "text-ink-faint"}`}
              title={fullStamp(m.created_at, locale)}>
          {m.translation && (
            <button type="button" onClick={() => setOriginal((o) => !o)} aria-pressed={original}
                    className="underline decoration-dotted underline-offset-2 hover:opacity-80">
              {original ? t("showTranslation") : t("translated")}
            </button>
          )}
          <time dateTime={m.created_at}>{clock(m.created_at, locale)}</time>
          {mine && <Ticks id={m.id} read={read} delivered={delivered} pending={m.pending} failed={m.failed} onDark />}
        </span>
      </div>
      {m.payload?.handoff && !mine && <p className="mt-1 px-1 text-xs text-ink-faint">{t("handoffNote")}</p>}
      {m.failed && <button type="button" onClick={onRetry} className="mt-1 text-xs font-semibold text-danger">{t("retry")}</button>}
      {warn.map((f) => (
        <p key={f} className="appear mt-1 inline-flex max-w-[78%] items-start gap-1.5 rounded-lg bg-signal-tint px-2.5 py-1.5 text-xs">
          <ShieldAlert size={14} className="mt-px shrink-0" /> {t.has(`risk.${f}`) ? t(`risk.${f}`) : f}
        </p>
      ))}
    </li>
  );
}

function AssistantStrip({ conversationId, paused, name, mode }: { conversationId: string; paused: boolean; name: string; mode: string }) {
  const t = useTranslations("inbox");
  const qc = useQueryClient();
  const toggle = async () => {
    await api(`/v1/conversations/${conversationId}/assistant`, { method: "PUT", body: { paused: !paused } });
    await qc.invalidateQueries({ queryKey: ["messages", conversationId] });
  };
  return (
    <div className="flex items-center gap-2 border-t border-line bg-cobalt-tint/50 px-4 py-1.5 text-xs">
      <Bot size={14} className={paused ? "text-ink-faint" : "text-cobalt"} />
      <span className="min-w-0 flex-1 truncate text-ink-soft">
        {paused ? t("assistantPausedHere", { name }) : t(mode === "always" ? "assistantOnAlways" : "assistantOnAway", { name })}
      </span>
      <button type="button" onClick={() => void toggle()} className="inline-flex items-center gap-1 font-semibold text-cobalt">
        {paused ? <><Play size={13} /> {t("resume")}</> : <><Pause size={13} /> {t("pauseHere")}</>}
      </button>
    </div>
  );
}

function ThreadMenu({ conversationId, page, otherName }: { conversationId: string; page: ThreadPage; otherName: string }) {
  const t = useTranslations("inbox");
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const pres = usePresenceAnim(open);
  const ref = useRef<HTMLDivElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const [goal, setGoal] = useState("");
  const [note, setNote] = useState<string | null>(null);
  const muted = page.muted_until && new Date(page.muted_until) > new Date();

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!ref.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  const patch = async (body: Record<string, unknown>) => {
    setOpen(false);
    await api(`/v1/conversations/${conversationId}`, { method: "PATCH", body });
    void qc.invalidateQueries({ queryKey: ["messages", conversationId] });
    void qc.invalidateQueries({ queryKey: ["inbox"] });
  };
  const ask = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await api(`/v1/conversations/${conversationId}/agent-sessions`, { method: "POST", body: { goal } });
      setGoal("");
      dialog.current?.close();
      setNote(t("askStarted"));
      setTimeout(() => setNote(null), 4000);
    } catch (err) {
      setNote(err instanceof ApiError ? err.problem.title : t("askFailed"));
    }
  };
  const theirAgent = page.participants[0]?.agent_enabled;
  const item = "flex w-full items-center gap-3 px-4 py-2.5 text-start text-[15px] hover:bg-canvas";
  return (
    <div className="relative" ref={ref}>
      <button type="button" className="btn-icon" aria-label={t("more")} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <EllipsisVertical size={20} />
      </button>
      {pres.mounted && (
        <div role="menu" data-state={pres.state} className="motion-pop absolute end-0 top-11 z-30 w-72 overflow-hidden rounded-[var(--radius-card)] bg-raised py-2 shadow-[var(--shadow-float)] ring-1 ring-line">
          <button role="menuitem" className={item} onClick={() => { setOpen(false); dialog.current?.showModal(); }}>
            <MessagesSquare size={17} className="text-cobalt" />
            <span><span className="block font-semibold">{t("askAssistants")}</span>
              <span className="block text-xs text-ink-soft">{theirAgent ? t("askAssistantsHint", { name: otherName }) : t("askNoAssistant", { name: otherName })}</span></span>
          </button>
          <div className="my-1 border-t border-line" />
          <button role="menuitem" className={item} onClick={() => void patch({ pinned: !page.pinned })}>
            {page.pinned ? <PinOff size={17} /> : <Pin size={17} />} {page.pinned ? t("unpin") : t("pin")}
          </button>
          {muted ? (
            <button role="menuitem" className={item} onClick={() => void patch({ unmute: true })}><BellRing size={17} /> {t("unmute")}</button>
          ) : (
            <>
              <button role="menuitem" className={item} onClick={() => void patch({ muted_until: new Date(Date.now() + 8 * 3_600_000).toISOString() })}><BellOff size={17} /> {t("mute8h")}</button>
              <button role="menuitem" className={item} onClick={() => void patch({ muted_until: "2999-01-01T00:00:00Z" })}><BellOff size={17} /> {t("muteAlways")}</button>
            </>
          )}
          <button role="menuitem" className={item} onClick={() => void patch({ archived: !page.archived })}>
            <Archive size={17} /> {page.archived ? t("unarchive") : t("archive")}
          </button>
          <Link role="menuitem" href="/account/assistant" className={item}><Home size={17} /> {t("assistantSettings")}</Link>
        </div>
      )}
      <dialog ref={dialog} className="m-auto w-[min(520px,calc(100vw-24px))] rounded-[var(--radius-card)] bg-raised p-0 text-ink shadow-[var(--shadow-float)] ring-1 ring-line">
        <form onSubmit={ask} className="space-y-4 p-6">
          <div className="flex items-start gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-cobalt-tint text-cobalt"><MessagesSquare size={20} /></span>
            <div className="min-w-0 flex-1">
              <h2 className="text-lg font-bold">{t("askAssistants")}</h2>
              <p className="text-sm text-ink-soft">{t("askExplain", { name: otherName })}</p>
            </div>
            <button type="button" className="btn-icon -m-2" aria-label={t("close")} onClick={() => dialog.current?.close()}><X size={18} /></button>
          </div>
          <textarea className="field min-h-32 py-3" value={goal} onChange={(e) => setGoal(e.target.value)} required minLength={3} maxLength={1000}
                    placeholder={t("askPlaceholder")} dir="auto" />
          <p className="text-xs text-ink-faint">{t("askRules")}</p>
          <button type="submit" className="btn-primary w-full"><Bot size={17} /> {t("askSend")}</button>
        </form>
      </dialog>
      {note && <p role="status" className="appear absolute end-0 top-12 z-30 w-64 rounded-xl bg-ink px-3 py-2 text-sm text-on-ink shadow-[var(--shadow-float)]">{note}</p>}
    </div>
  );
}

function ThreadSkeleton() {
  return (
    <div className="space-y-3 py-4">
      {[60, 40, 72, 30, 55].map((w, i) => (
        <div key={i} className={`flex ${i % 2 ? "justify-end" : ""}`}><span className="skeleton h-10 rounded-2xl" style={{ width: `${w}%` }} /></div>
      ))}
    </div>
  );
}
