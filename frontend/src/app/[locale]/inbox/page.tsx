"use client";

import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { relativeTime } from "@/lib/format";
import { realtime } from "@/lib/realtime";
import type { Conversation, Message } from "@/lib/types";

export default function InboxPage() {
  return (
    <Suspense>
      <Inbox />
    </Suspense>
  );
}

function Inbox() {
  const t = useTranslations("inbox");
  const locale = useLocale();
  const { session, ready } = useAuth();
  const router = useRouter();
  const qc = useQueryClient();
  const active = useSearchParams().get("c");

  useEffect(() => {
    if (ready && !session) router.replace({ pathname: "/login", query: { next: "/inbox" } });
  }, [ready, session, router]);

  const conversations = useQuery({
    queryKey: ["inbox"],
    queryFn: () => api<Conversation[]>("/v1/conversations"),
    enabled: Boolean(session),
  });

  useEffect(() => {
    if (!session) return;
    return realtime.subscribe((ev) => {
      if (ev.type === "message") {
        void qc.invalidateQueries({ queryKey: ["inbox"] });
        void qc.invalidateQueries({ queryKey: ["messages", ev.conversation_id] });
      }
    });
  }, [session, qc]);

  return (
    <div className="container-page py-6">
      <h1 className="mb-4 text-2xl font-extrabold">{t("title")}</h1>
      <div className="card grid h-[calc(100dvh-170px)] overflow-hidden md:grid-cols-[320px_1fr]">
        <ul className={`overflow-y-auto border-e border-line ${active ? "hidden md:block" : ""}`}>
          {conversations.data?.length === 0 && <li className="p-6 text-ink-soft">{t("empty")}</li>}
          {conversations.data?.map((c) => (
            <li key={c.id}>
              <Link href={`/inbox?c=${c.id}`}
                    className={`block border-b border-line px-4 py-3 hover:bg-black/[0.03] ${active === c.id ? "bg-brand-tint" : ""}`}>
                <div className="flex items-baseline gap-2">
                  <span className="me-auto truncate font-semibold">{c.others?.[0]?.name ?? "—"}</span>
                  {c.last_message_at && <span className="text-xs text-ink-faint">{relativeTime(c.last_message_at, locale)}</span>}
                </div>
                <p className="truncate text-sm text-ink-soft">{c.title}</p>
                <div className="flex items-center gap-2">
                  <p className="me-auto truncate text-sm">{c.last_message_preview}</p>
                  {c.unread_count > 0 && <span className="rounded-full bg-brand px-2 text-xs font-bold text-white">{c.unread_count}</span>}
                </div>
              </Link>
            </li>
          ))}
        </ul>
        {active ? <Thread key={active} conversationId={active} me={session?.account_id ?? ""} /> : <div className="hidden md:block" />}
      </div>
    </div>
  );
}

function Thread({ conversationId, me }: { conversationId: string; me: string }) {
  const t = useTranslations("inbox");
  const qc = useQueryClient();
  const [text, setText] = useState("");
  const [outbox, setOutbox] = useState<Message[]>([]);
  const bottom = useRef<HTMLDivElement>(null);

  const history = useInfiniteQuery({
    queryKey: ["messages", conversationId],
    queryFn: ({ pageParam }) =>
      api<{ items: Message[]; next_before: string | null }>(`/v1/conversations/${conversationId}/messages`, {
        query: { before: pageParam ?? undefined, limit: 50 },
      }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_before,
  });
  const messages = [...(history.data?.pages.flatMap((p) => p.items) ?? [])].reverse();
  const shown = [...messages, ...outbox.filter((o) => !messages.some((m) => m.client_message_id === o.client_message_id))];
  const newest = messages.at(-1)?.id;

  useEffect(() => bottom.current?.scrollIntoView({ block: "end" }), [shown.length]);
  useEffect(() => {
    if (newest) void api(`/v1/conversations/${conversationId}/read`, { method: "POST", query: { message_id: newest } }).catch(() => undefined);
  }, [conversationId, newest]);

  async function send(e: FormEvent) {
    e.preventDefault();
    const body = text.trim();
    if (!body) return;
    // Optimistic: show immediately; the client id makes retries safe (server dedupes on it).
    const pending: Message = { id: `tmp-${Date.now()}`, conversation_id: conversationId, sender_account_id: me, sent_by: "human",
      kind: "text", body, risk_flags: [], client_message_id: newClientId(), created_at: new Date().toISOString(), pending: true };
    setOutbox((o) => [...o, pending]);
    setText("");
    try {
      await api(`/v1/conversations/${conversationId}/messages`, { method: "POST", body: { body, client_message_id: pending.client_message_id } });
      await qc.invalidateQueries({ queryKey: ["messages", conversationId] });
      setOutbox((o) => o.filter((m) => m.client_message_id !== pending.client_message_id));
    } catch {
      setOutbox((o) => o.map((m) => (m.client_message_id === pending.client_message_id ? { ...m, pending: false, risk_flags: ["failed"] } : m)));
    }
  }

  return (
    <section className="flex min-h-0 flex-col">
      <div className="flex-1 space-y-2 overflow-y-auto p-4">
        {history.hasNextPage && (
          <button className="btn-ghost mx-auto block h-8 text-sm" onClick={() => void history.fetchNextPage()}>…</button>
        )}
        {shown.map((m) => {
          const mine = m.sender_account_id === me;
          const warn = !mine ? m.risk_flags.filter((f) => f !== "contact_shared" && f !== "external_link") : [];
          return (
            <div key={m.id} className={`flex flex-col ${mine ? "items-end" : "items-start"}`}>
              <div className={`max-w-[78%] rounded-2xl px-3.5 py-2 ${mine ? "bg-brand text-white" : "bg-black/[0.05]"} ${m.pending ? "opacity-60" : ""}`}>
                <p className="whitespace-pre-wrap break-words">{m.translation ?? m.body}</p>
              </div>
              {warn.map((f) => (
                <p key={f} className="mt-1 inline-flex max-w-[78%] items-start gap-1.5 rounded-lg bg-sun/20 px-2.5 py-1.5 text-xs">
                  <ShieldAlert size={14} className="mt-px shrink-0" /> {t.has(`risk.${f}`) ? t(`risk.${f}`) : f}
                </p>
              ))}
            </div>
          );
        })}
        <div ref={bottom} />
      </div>
      <form onSubmit={send} className="flex gap-2 border-t border-line p-3">
        <input className="field" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("placeholder")} maxLength={4000} />
        <button className="btn-primary" type="submit">{t("send")}</button>
      </form>
    </section>
  );
}
