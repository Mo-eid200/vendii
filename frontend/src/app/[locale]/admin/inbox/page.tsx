"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowLeft, Inbox as InboxIcon, Loader2, Mail, MailOpen, Paperclip, PenSquare, RotateCcw, Search, Send, ShieldAlert, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useToast } from "@/components/admin/ui";
import { api, ApiError } from "@/lib/api";

interface Box { address: string; name: string; description: string | null; is_catch_all: boolean; unread: number; open: number }
interface ThreadRow {
  id: string; mailbox: string; subject: string; counterpart_email: string; counterpart_name: string | null;
  status: "open" | "pending" | "closed" | "spam"; unread: boolean; message_count: number; snippet: string | null; last_message_at: string;
}
interface Message {
  id: string; direction: "in" | "out"; from_email: string; from_name: string | null; to_emails: string[]; cc_emails: string[];
  subject: string | null; body_text: string | null; body_html: string | null; created_at: string; author: string | null;
  attachments: { id: string; filename: string | null; content_type: string | null; size: number | null; inline: boolean }[];
}
interface Thread extends ThreadRow { messages: Message[] }

const STATUS_TONE: Record<string, string> = {
  open: "bg-cobalt-tint text-cobalt", pending: "bg-signal-tint text-ink", closed: "bg-canvas text-ink-soft", spam: "bg-danger-tint text-danger",
};

export default function InboxPage() {
  return <Suspense fallback={<div className="skeleton h-96" />}><Inbox /></Suspense>;
}

function Inbox() {
  const t = useTranslations("admin.inbox");
  const f = useFormatter();
  const sp = useSearchParams();
  const [box, setBox] = useState<string | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [query, setQuery] = useState("");
  const [openId, setOpenId] = useState<string | null>(sp.get("thread"));
  const [composing, setComposing] = useState(false);
  const boxes = useQuery({ queryKey: ["inbox-boxes"], queryFn: () => api<Box[]>("/v1/admin/inbox/mailboxes"), refetchInterval: 30_000 });
  const list = useQuery({
    queryKey: ["inbox", box, status, query],
    queryFn: () => api<ThreadRow[]>("/v1/admin/inbox", { query: { mailbox: box ?? undefined, status: status ?? undefined, q: query || undefined } }),
    refetchInterval: 30_000,
  });
  useEffect(() => { const id = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(id); }, [q]);
  const totalUnread = (boxes.data ?? []).reduce((n, b) => n + Number(b.unread), 0);

  if (boxes.isError) return <p className="panel p-8 text-center text-ink-soft">{t("noAccess")}</p>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto flex items-center gap-2 text-[26px] font-bold"><InboxIcon size={24} /> {t("title")}</h1>
        <button type="button" className="btn-primary" onClick={() => setComposing(true)}><PenSquare size={16} /> {t("compose")}</button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[220px_minmax(280px,380px)_1fr]">
        {/* mailboxes */}
        <nav className="space-y-1" aria-label={t("mailboxes")}>
          <BoxButton on={box === null} onClick={() => setBox(null)} icon={<InboxIcon size={16} />} label={t("all")} count={totalUnread} />
          {boxes.data?.map((b) => (
            <BoxButton key={b.address} on={box === b.address} onClick={() => setBox(b.address)} icon={<Mail size={16} />}
                       label={b.address.split("@")[0]!} sub={b.name} count={Number(b.unread)} />
          ))}
          <div className="pt-3">
            <p className="px-3 pb-1 text-xs font-semibold uppercase tracking-wide text-ink-faint">{t("status")}</p>
            {[null, "open", "pending", "closed", "spam"].map((s) => (
              <button key={s ?? "active"} type="button" onClick={() => setStatus(s)}
                      className={`block w-full rounded-lg px-3 py-1.5 text-start text-sm ${status === s ? "bg-cobalt-tint font-semibold text-cobalt" : "text-ink-soft hover:bg-canvas"}`}>
                {t(`statusName.${s ?? "active"}`)}
              </button>
            ))}
          </div>
        </nav>

        {/* threads */}
        <section className={`panel flex min-h-[520px] flex-col overflow-hidden ${openId ? "hidden lg:flex" : ""}`}>
          <div className="relative border-b border-line p-3">
            <Search size={15} className="pointer-events-none absolute start-6 top-1/2 -translate-y-1/2 text-ink-faint" />
            <input className="field h-10 ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} />
          </div>
          <ul className="flex-1 divide-y divide-line overflow-y-auto">
            {list.isLoading && <li className="p-4"><div className="skeleton h-16" /></li>}
            {list.data?.length === 0 && <li className="p-8 text-center text-sm text-ink-faint">{t("empty")}</li>}
            {list.data?.map((th) => (
              <li key={th.id}>
                <button type="button" onClick={() => setOpenId(th.id)}
                        className={`block w-full px-4 py-3 text-start transition ${openId === th.id ? "bg-cobalt-tint/50" : "hover:bg-canvas"}`}>
                  <div className="flex items-center gap-2">
                    {th.unread && <span className="h-2 w-2 shrink-0 rounded-full bg-cobalt" aria-label={t("unread")} />}
                    <span className={`truncate ${th.unread ? "font-bold" : "font-semibold"}`}>{th.counterpart_name || th.counterpart_email}</span>
                    <span className="ms-auto shrink-0 text-xs text-ink-faint">{f.relativeTime(new Date(th.last_message_at))}</span>
                  </div>
                  <p className={`truncate text-sm ${th.unread ? "font-semibold" : ""}`} dir="auto">{th.subject}</p>
                  <div className="mt-0.5 flex items-center gap-2">
                    <p className="min-w-0 flex-1 truncate text-xs text-ink-faint" dir="auto">{th.snippet}</p>
                    {box === null && <span className="shrink-0 text-[11px] text-ink-faint">{th.mailbox.split("@")[0]}</span>}
                    <span className={`badge h-5 shrink-0 px-1.5 text-[10px] ${STATUS_TONE[th.status]}`}>{t(`statusName.${th.status}`)}</span>
                  </div>
                </button>
              </li>
            ))}
          </ul>
        </section>

        {/* conversation */}
        <section className={`min-w-0 ${openId ? "" : "hidden lg:block"}`}>
          {openId ? <Conversation id={openId} onBack={() => setOpenId(null)} />
            : <div className="panel flex h-full min-h-[520px] flex-col items-center justify-center gap-2 text-ink-faint"><MailOpen size={36} />{t("pick")}</div>}
        </section>
      </div>

      {composing && boxes.data && (
        <Compose boxes={boxes.data} initial={box} onClose={() => setComposing(false)} onSent={(id) => { setComposing(false); setOpenId(id); }} />
      )}
    </div>
  );
}

function BoxButton({ on, onClick, icon, label, sub, count }: { on: boolean; onClick(): void; icon: React.ReactNode; label: string; sub?: string; count: number }) {
  return (
    <button type="button" onClick={onClick}
            className={`flex w-full items-center gap-2.5 rounded-lg px-3 py-2 text-start ${on ? "bg-cobalt text-on-cobalt" : "hover:bg-canvas"}`}>
      {icon}
      <span className="min-w-0 flex-1">
        <span className="block truncate text-sm font-semibold">{label}</span>
        {sub && <span className={`block truncate text-[11px] ${on ? "text-white/70" : "text-ink-faint"}`}>{sub}</span>}
      </span>
      {count > 0 && <span className={`rounded-full px-1.5 text-xs font-bold ${on ? "bg-white/25" : "bg-cobalt text-on-cobalt"}`}>{count}</span>}
    </button>
  );
}

function Conversation({ id, onBack }: { id: string; onBack(): void }) {
  const t = useTranslations("admin.inbox");
  const f = useFormatter();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["inbox-thread", id], queryFn: () => api<Thread>(`/v1/admin/inbox/${id}`) });
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const th = q.data;
  const refresh = async (data?: Thread) => {
    if (data) qc.setQueryData(["inbox-thread", id], data);
    await qc.invalidateQueries({ queryKey: ["inbox"] });
    await qc.invalidateQueries({ queryKey: ["inbox-boxes"] });
  };
  useEffect(() => { if (q.data) void refresh(); }, [q.data?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setBody(""); }, [id]);

  async function send(close: boolean) {
    if (!body.trim()) return;
    setBusy(true);
    try {
      await refresh(await api<Thread>(`/v1/admin/inbox/${id}/reply`, { method: "POST", body: { body, close } }));
      setBody("");
      toast(t("sent"));
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : String(e), "error");
    } finally {
      setBusy(false);
    }
  }
  async function setStatus(status: string) {
    try { await refresh(await api<Thread>(`/v1/admin/inbox/${id}`, { method: "PATCH", body: { status } })); }
    catch (e) { toast(e instanceof ApiError ? e.problem.title : String(e), "error"); }
  }

  if (!th) return <div className="skeleton h-96" />;
  return (
    <div className="panel flex min-h-[520px] flex-col overflow-hidden">
      <header className="flex flex-wrap items-center gap-2 border-b border-line px-4 py-3">
        <button type="button" className="btn-icon lg:hidden" onClick={onBack} aria-label={t("back")}><ArrowLeft size={18} className="rtl:-scale-x-100" /></button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-lg font-bold" dir="auto">{th.subject}</h2>
          <p className="truncate text-sm text-ink-soft">{th.counterpart_name ? `${th.counterpart_name} · ` : ""}<span dir="ltr">{th.counterpart_email}</span> → {th.mailbox}</p>
        </div>
        <span className={`badge h-6 px-2 text-xs ${STATUS_TONE[th.status]}`}>{t(`statusName.${th.status}`)}</span>
        {th.status !== "closed" && <button type="button" className="chip h-9" onClick={() => void setStatus("closed")}><Archive size={14} /> {t("close")}</button>}
        {th.status !== "open" && <button type="button" className="chip h-9" onClick={() => void setStatus("open")}><RotateCcw size={14} /> {t("reopen")}</button>}
        {th.status !== "spam" && <button type="button" className="chip h-9 text-danger" onClick={() => void setStatus("spam")}><ShieldAlert size={14} /> {t("spam")}</button>}
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto bg-canvas/40 p-4">
        {th.messages.map((m) => (
          <article key={m.id} className={`rounded-[var(--radius-card)] border bg-surface ${m.direction === "out" ? "border-cobalt/30 sm:ms-10" : "border-line sm:me-10"}`}>
            <div className="flex flex-wrap items-baseline gap-x-2 border-b border-line px-4 py-2.5 text-sm">
              <b>{m.direction === "out" ? (m.from_name ?? m.from_email) : (m.from_name || m.from_email)}</b>
              <span className="text-ink-faint" dir="ltr">&lt;{m.from_email}&gt;</span>
              {m.direction === "out" && m.author && <span className="text-xs text-ink-faint">· {t("by", { who: m.author })}</span>}
              <span className="ms-auto text-xs text-ink-faint">{f.dateTime(new Date(m.created_at), { dateStyle: "medium", timeStyle: "short" })}</span>
            </div>
            <MessageBody m={m} />
            {m.attachments.filter((a) => !a.inline).length > 0 && (
              <div className="flex flex-wrap gap-2 border-t border-line px-4 py-2.5">
                {m.attachments.filter((a) => !a.inline).map((a) => (
                  <button key={a.id} type="button" className="chip h-8 text-xs"
                          onClick={() => void api<{ url: string }>(`/v1/admin/inbox/messages/${m.id}/attachments/${a.id}`)
                            .then((r) => window.open(r.url, "_blank", "noopener"))}>
                    <Paperclip size={13} /> {a.filename ?? a.id}{a.size ? ` · ${Math.ceil(a.size / 1024)} KB` : ""}
                  </button>
                ))}
              </div>
            )}
          </article>
        ))}
      </div>

      {th.status !== "spam" && (
        <div className="border-t border-line p-3">
          <p className="mb-1.5 text-xs text-ink-faint">{t("replyFrom", { box: th.mailbox, to: th.counterpart_email })}</p>
          <textarea className="field min-h-28 resize-y" dir="auto" value={body} placeholder={t("replyPlaceholder")} onChange={(e) => setBody(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(false); } }} />
          <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
            <span className="me-auto text-xs text-ink-faint">{t("shortcut")}</span>
            <button type="button" className="btn-ghost" disabled={busy || !body.trim()} onClick={() => void send(true)}>{t("sendClose")}</button>
            <button type="button" className="btn-primary" disabled={busy || !body.trim()} onClick={() => void send(false)}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} className="rtl:-scale-x-100" />} {t("send")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** The message as it was written: HTML in a sandboxed frame (no scripts, links open outside), text otherwise. */
function MessageBody({ m }: { m: Message }) {
  const srcDoc = useMemo(() => m.body_html
    ? `<!doctype html><html><head><meta charset="utf-8"><base target="_blank"><style>body{margin:0;padding:16px;font:14px/1.6 -apple-system,BlinkMacSystemFont,'Segoe UI',Arial,sans-serif;color:#1f2328;background:#fff;word-wrap:break-word}img{max-width:100%;height:auto}blockquote{color:#666}</style></head><body>${m.body_html}</body></html>`
    : null, [m.body_html]);
  const [h, setH] = useState(160);
  if (!srcDoc) return <pre className="whitespace-pre-wrap px-4 py-3 font-sans text-[15px]" dir="auto">{m.body_text}</pre>;
  return (
    <iframe title={m.subject ?? "message"} sandbox="allow-popups allow-popups-to-escape-sandbox allow-same-origin" srcDoc={srcDoc}
            className="block w-full rounded-b-[var(--radius-card)] bg-white" style={{ height: h }}
            onLoad={(e) => { const d = e.currentTarget.contentDocument; if (d) setH(Math.min(1600, d.documentElement.scrollHeight + 8)); }} />
  );
}

function Compose({ boxes, initial, onClose, onSent }: { boxes: Box[]; initial: string | null; onClose(): void; onSent(id: string): void }) {
  const t = useTranslations("admin.inbox");
  const toast = useToast();
  const [from, setFrom] = useState(initial ?? boxes[0]?.address ?? "");
  const [to, setTo] = useState("");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  async function send() {
    setBusy(true);
    try {
      const th = await api<Thread>("/v1/admin/inbox/compose", { method: "POST", body: { mailbox: from, to, subject, body } });
      toast(t("sent"));
      onSent(th.id);
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : String(e), "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center sm:p-4" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="w-full max-w-xl rounded-t-[var(--radius-page)] bg-surface p-5 sm:rounded-[var(--radius-page)]" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center"><h2 className="me-auto text-lg font-bold">{t("compose")}</h2>
          <button type="button" className="btn-icon" onClick={onClose} aria-label={t("cancel")}><X size={18} /></button></div>
        <div className="mt-4 space-y-3">
          <label className="block"><span className="label">{t("from")}</span>
            <select className="field" value={from} onChange={(e) => setFrom(e.target.value)}>
              {boxes.map((b) => <option key={b.address} value={b.address}>{b.name} &lt;{b.address}&gt;</option>)}
            </select></label>
          <label className="block"><span className="label">{t("to")}</span>
            <input className="field" dir="ltr" type="email" value={to} onChange={(e) => setTo(e.target.value)} placeholder="name@example.com" /></label>
          <label className="block"><span className="label">{t("subject")}</span>
            <input className="field" dir="auto" value={subject} onChange={(e) => setSubject(e.target.value)} /></label>
          <label className="block"><span className="label">{t("message")}</span>
            <textarea className="field min-h-40" dir="auto" value={body} onChange={(e) => setBody(e.target.value)} /></label>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button type="button" className="btn-ghost" onClick={onClose}>{t("cancel")}</button>
          <button type="button" className="btn-primary" disabled={busy || !to || !subject.trim() || !body.trim()} onClick={() => void send()}>
            {busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} className="rtl:-scale-x-100" />} {t("send")}
          </button>
        </div>
      </div>
    </div>
  );
}
