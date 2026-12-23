"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Archive, ArrowLeft, AtSign, BookmarkPlus, Inbox as InboxIcon, Loader2, Mail, MailOpen, MessageSquareText, Paperclip, PenSquare, RotateCcw, Search, Send, ShieldAlert, StickyNote, Trash2, User, UserMinus, Users, X } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useFormatter, useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useState } from "react";
import { useToast } from "@/components/admin/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";

interface Box { address: string; name: string; description: string | null; is_catch_all: boolean; unread: number; open: number }
interface ThreadRow {
  id: string; mailbox: string; subject: string; counterpart_email: string; counterpart_name: string | null;
  status: "open" | "pending" | "closed" | "spam"; unread: boolean; message_count: number; snippet: string | null; last_message_at: string;
  assignee_user_id: string | null; assignee_name: string | null; note_count?: number;
}
interface Message {
  id: string; direction: "in" | "out"; from_email: string; from_name: string | null; to_emails: string[]; cc_emails: string[];
  subject: string | null; body_text: string | null; body_html: string | null; created_at: string; author: string | null;
  attachments: { id: string; filename: string | null; content_type: string | null; size: number | null; inline: boolean }[];
}
interface Note { id: string; body: string; created_at: string; author_user_id: string | null; author: string | null }
interface Thread extends ThreadRow { messages: Message[]; notes: Note[] }
interface Counts { mine: number; unassigned: number; unread: number; open: number; pending: number; closed: number; spam: number }
interface Person { user_id: string; email: string; name: string }
interface SavedReply { id: string; title: string; body: string; mailbox: string | null }
type Who = "me" | "none" | null;

/** "AK" for Ana Kodra, "D" for desk@vendii.net. */
const initials = (name: string) => name.split(/[\s@.]+/).filter(Boolean).slice(0, 2).map((w) => w[0]!.toUpperCase()).join("");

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
  const [managing, setManaging] = useState(false);
  const [who, setWho] = useState<Who>(null);
  const boxes = useQuery({ queryKey: ["inbox-boxes"], queryFn: () => api<Box[]>("/v1/admin/inbox/mailboxes"), refetchInterval: 30_000 });
  const counts = useQuery({ queryKey: ["inbox-counts"], queryFn: () => api<Counts>("/v1/admin/inbox/counts"), refetchInterval: 30_000 });
  const list = useQuery({
    queryKey: ["inbox", box, status, query, who],
    queryFn: () => api<ThreadRow[]>("/v1/admin/inbox", {
      query: { mailbox: box ?? undefined, status: status ?? undefined, q: query || undefined, assignee: who ?? undefined },
    }),
    refetchInterval: 30_000,
  });
  useEffect(() => { const id = setTimeout(() => setQuery(q.trim()), 300); return () => clearTimeout(id); }, [q]);
  const totalUnread = (boxes.data ?? []).reduce((n, b) => n + Number(b.unread), 0);

  if (boxes.isError) return <p className="panel p-8 text-center text-ink-soft">{t("noAccess")}</p>;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto flex items-center gap-2 text-[26px] font-bold"><InboxIcon size={24} /> {t("title")}</h1>
        <Link href="/admin/r/mailboxes" className="chip h-10"><AtSign size={15} /> {t("addresses")}</Link>
        <button type="button" className="chip h-10" onClick={() => setManaging(true)}><MessageSquareText size={15} /> {t("savedReplies")}</button>
        <button type="button" className="btn-primary" onClick={() => setComposing(true)}><PenSquare size={16} /> {t("compose")}</button>
      </div>

      <div className="grid gap-4 lg:grid-cols-[220px_minmax(280px,380px)_1fr]">
        {/* mailboxes */}
        <nav className="space-y-1" aria-label={t("mailboxes")}>
          <BoxButton on={who === "me"} onClick={() => setWho(who === "me" ? null : "me")} icon={<User size={16} />} label={t("mine")}
                     count={counts.data?.mine ?? 0} />
          <BoxButton on={who === "none"} onClick={() => setWho(who === "none" ? null : "none")} icon={<Users size={16} />} label={t("unassigned")}
                     count={counts.data?.unassigned ?? 0} />
          <div className="my-2 border-t border-line" />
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
                    {Number(th.note_count ?? 0) > 0 && <StickyNote size={13} className="shrink-0 text-signal" aria-label={t("hasNotes")} />}
                    {th.assignee_name && (
                      <span title={t("assignedTo", { who: th.assignee_name })}
                            className="grid h-5 w-5 shrink-0 place-items-center rounded-full bg-ink/10 text-[9px] font-bold text-ink-soft">
                        {initials(th.assignee_name)}
                      </span>
                    )}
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

      {managing && <SavedReplies boxes={boxes.data ?? []} onClose={() => setManaging(false)} />}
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
  const people = useQuery({ queryKey: ["inbox-people"], queryFn: () => api<Person[]>("/v1/admin/inbox/people"), staleTime: 300_000 });
  const me = useQuery({ queryKey: ["me-id"], queryFn: () => api<{ user_id: string }>("/v1/me"), staleTime: 600_000 });
  const [body, setBody] = useState("");
  const [mode, setMode] = useState<"reply" | "note">("reply");
  const [busy, setBusy] = useState(false);
  const th = q.data;
  const replies = useQuery({
    queryKey: ["inbox-replies", th?.mailbox], enabled: !!th,
    queryFn: () => api<SavedReply[]>("/v1/admin/inbox/replies", { query: { mailbox: th?.mailbox } }),
  });
  const refresh = async (data?: Thread) => {
    if (data) qc.setQueryData(["inbox-thread", id], data);
    await qc.invalidateQueries({ queryKey: ["inbox"] });
    await qc.invalidateQueries({ queryKey: ["inbox-boxes"] });
    await qc.invalidateQueries({ queryKey: ["inbox-counts"] });
  };
  useEffect(() => { if (q.data) void refresh(); }, [q.data?.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setBody(""); setMode("reply"); }, [id]);
  const fail = (e: unknown) => toast(e instanceof ApiError ? e.problem.title : String(e), "error");

  /** The conversation's messages and the team's notes, in the order they happened. */
  const timeline = useMemo(() => {
    if (!th) return [];
    const items: ({ kind: "msg"; at: string; m: Message } | { kind: "note"; at: string; n: Note })[] = [
      ...th.messages.map((m) => ({ kind: "msg" as const, at: m.created_at, m })),
      ...(th.notes ?? []).map((n) => ({ kind: "note" as const, at: n.created_at, n })),
    ];
    return items.sort((a, b) => a.at.localeCompare(b.at));
  }, [th]);

  async function assign(assignee: string | null) {
    try { await refresh(await api<Thread>(`/v1/admin/inbox/${id}`, { method: "PATCH", body: { assignee } })); }
    catch (e) { fail(e); }
  }
  async function addNote() {
    if (!body.trim()) return;
    setBusy(true);
    try {
      const notes = await api<Note[]>(`/v1/admin/inbox/${id}/notes`, { method: "POST", body: { body } });
      qc.setQueryData<Thread>(["inbox-thread", id], (old) => old ? { ...old, notes } : old);
      await qc.invalidateQueries({ queryKey: ["inbox"] });
      setBody("");
      toast(t("noteSaved"));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function deleteNote(noteId: string) {
    if (!window.confirm(t("deleteNoteConfirm"))) return;
    try {
      await api(`/v1/admin/inbox/notes/${noteId}`, { method: "DELETE" });
      qc.setQueryData<Thread>(["inbox-thread", id], (old) => old ? { ...old, notes: old.notes.filter((n) => n.id !== noteId) } : old);
    } catch (e) { fail(e); }
  }
  function insertReply(r: SavedReply) {
    const name = th?.counterpart_name?.split(/\s+/)[0] || "";
    const text = r.body.replaceAll("{name}", name).replaceAll(" ,", ",");
    setBody((b) => (b.trim() ? `${b.trimEnd()}\n\n${text}` : text));
    setMode("reply");
  }
  async function saveAsReply() {
    const title = window.prompt(t("savedReplyName"));
    if (!title?.trim() || !body.trim()) return;
    try {
      await api("/v1/admin/inbox/replies", { method: "POST", body: { title, body, mailbox: th?.mailbox ?? null } });
      await qc.invalidateQueries({ queryKey: ["inbox-replies"] });
      toast(t("savedReplySaved"));
    } catch (e) { fail(e); }
  }

  async function send(close: boolean) {
    if (!body.trim()) return;
    setBusy(true);
    try {
      await refresh(await api<Thread>(`/v1/admin/inbox/${id}/reply`, { method: "POST", body: { body, close } }));
      setBody("");
      toast(t("sent"));
    } catch (e) {
      fail(e);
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
        <label className="sr-only" htmlFor={`assignee-${id}`}>{t("assignee")}</label>
        <select id={`assignee-${id}`} className="field h-9 w-auto min-w-36 py-0 text-sm" value={th.assignee_user_id ?? ""}
                onChange={(e) => void assign(e.target.value || null)}>
          <option value="">{t("nobody")}</option>
          {th.assignee_user_id && !people.data?.some((p) => p.user_id === th.assignee_user_id) && (
            <option value={th.assignee_user_id}>{th.assignee_name ?? "—"}</option>
          )}
          {people.data?.map((p) => <option key={p.user_id} value={p.user_id}>{p.user_id === me.data?.user_id ? t("meName", { name: p.name }) : p.name}</option>)}
        </select>
        {th.assignee_user_id !== me.data?.user_id
          ? <button type="button" className="chip h-9" onClick={() => void assign("me")}><User size={14} /> {t("takeIt")}</button>
          : <button type="button" className="chip h-9" onClick={() => void assign(null)}><UserMinus size={14} /> {t("letGo")}</button>}
        {th.status !== "closed" && <button type="button" className="chip h-9" onClick={() => void setStatus("closed")}><Archive size={14} /> {t("close")}</button>}
        {th.status !== "open" && <button type="button" className="chip h-9" onClick={() => void setStatus("open")}><RotateCcw size={14} /> {t("reopen")}</button>}
        {th.status !== "spam" && <button type="button" className="chip h-9 text-danger" onClick={() => void setStatus("spam")}><ShieldAlert size={14} /> {t("spam")}</button>}
      </header>

      <div className="flex-1 space-y-4 overflow-y-auto bg-canvas/40 p-4">
        {timeline.map((item) => item.kind === "note" ? (
          <aside key={`n-${item.n.id}`} className="rounded-[var(--radius-card)] border border-signal/40 bg-signal-tint/60 px-4 py-3 text-sm sm:mx-10">
            <div className="flex items-center gap-2 text-xs text-ink-soft">
              <StickyNote size={13} /> <b>{t("internalNote")}</b> · {item.n.author ?? "—"}
              <span className="ms-auto">{f.dateTime(new Date(item.n.created_at), { dateStyle: "medium", timeStyle: "short" })}</span>
              {item.n.author_user_id === me.data?.user_id && (
                <button type="button" className="btn-icon h-6 w-6" aria-label={t("deleteNote")} onClick={() => void deleteNote(item.n.id)}><Trash2 size={13} /></button>
              )}
            </div>
            <p className="mt-1 whitespace-pre-wrap" dir="auto">{item.n.body}</p>
          </aside>
        ) : <MessageCard key={item.m.id} m={item.m} />)}
      </div>

      <div className="border-t border-line p-3">
        <div className="mb-2 flex flex-wrap items-center gap-1">
          {th.status !== "spam" && (
            <button type="button" onClick={() => setMode("reply")}
                    className={`rounded-full px-3 py-1 text-xs font-semibold ${mode === "reply" ? "bg-cobalt text-on-cobalt" : "text-ink-soft hover:bg-canvas"}`}>
              {t("replyTab")}
            </button>
          )}
          <button type="button" onClick={() => setMode("note")}
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${mode === "note" || th.status === "spam" ? "bg-signal text-ink" : "text-ink-soft hover:bg-canvas"}`}>
            <StickyNote size={12} className="me-1 inline" />{t("noteTab")}
          </button>
          {mode === "reply" && th.status !== "spam" && (replies.data?.length ?? 0) > 0 && (
            <select className="field ms-auto h-8 w-auto max-w-56 py-0 text-xs" value="" aria-label={t("insertSaved")}
                    onChange={(e) => { const r = replies.data?.find((x) => x.id === e.target.value); if (r) insertReply(r); }}>
              <option value="">{t("insertSaved")}</option>
              {replies.data?.map((r) => <option key={r.id} value={r.id}>{r.title}</option>)}
            </select>
          )}
        </div>
        {mode === "reply" && th.status !== "spam" ? (
          <>
            <p className="mb-1.5 text-xs text-ink-faint">{t("replyFrom", { box: th.mailbox, to: th.counterpart_email })}</p>
            <textarea className="field min-h-28 resize-y" dir="auto" value={body} placeholder={t("replyPlaceholder")} onChange={(e) => setBody(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void send(false); } }} />
            <div className="mt-2 flex flex-wrap items-center justify-end gap-2">
              <span className="me-auto text-xs text-ink-faint">{t("shortcut")}</span>
              <button type="button" className="btn-ghost" disabled={!body.trim()} onClick={() => void saveAsReply()} title={t("saveAsReply")}>
                <BookmarkPlus size={16} /> <span className="hidden sm:inline">{t("saveAsReply")}</span>
              </button>
              <button type="button" className="btn-ghost" disabled={busy || !body.trim()} onClick={() => void send(true)}>{t("sendClose")}</button>
              <button type="button" className="btn-primary" disabled={busy || !body.trim()} onClick={() => void send(false)}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} className="rtl:-scale-x-100" />} {t("send")}
              </button>
            </div>
          </>
        ) : (
          <>
            <p className="mb-1.5 text-xs text-ink-faint">{t("noteHint")}</p>
            <textarea className="field min-h-24 resize-y border-signal/50 bg-signal-tint/30" dir="auto" value={body} placeholder={t("notePlaceholder")}
                      onChange={(e) => setBody(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void addNote(); } }} />
            <div className="mt-2 flex justify-end">
              <button type="button" className="btn-primary" disabled={busy || !body.trim()} onClick={() => void addNote()}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <StickyNote size={16} />} {t("addNote")}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}

/** The team's saved replies: add, change, remove. "{name}" becomes the person's first name when used. */
function SavedReplies({ boxes, onClose }: { boxes: Box[]; onClose(): void }) {
  const t = useTranslations("admin.inbox");
  const qc = useQueryClient();
  const toast = useToast();
  const list = useQuery({ queryKey: ["inbox-replies", "all"], queryFn: () => api<SavedReply[]>("/v1/admin/inbox/replies") });
  const blank = { id: "", title: "", body: "", mailbox: null as string | null };
  const [edit, setEdit] = useState<SavedReply>(blank);
  const [busy, setBusy] = useState(false);
  const fail = (e: unknown) => toast(e instanceof ApiError ? e.problem.title : String(e), "error");
  async function save() {
    setBusy(true);
    try {
      const body = { title: edit.title, body: edit.body, mailbox: edit.mailbox || null };
      await api(edit.id ? `/v1/admin/inbox/replies/${edit.id}` : "/v1/admin/inbox/replies", { method: edit.id ? "PUT" : "POST", body });
      await qc.invalidateQueries({ queryKey: ["inbox-replies"] });
      setEdit(blank);
      toast(t("savedReplySaved"));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function remove(r: SavedReply) {
    if (!window.confirm(t("deleteReplyConfirm", { title: r.title }))) return;
    try { await api(`/v1/admin/inbox/replies/${r.id}`, { method: "DELETE" }); await qc.invalidateQueries({ queryKey: ["inbox-replies"] }); }
    catch (e) { fail(e); }
  }
  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/50 sm:items-center sm:p-4" role="dialog" aria-modal="true" onClick={onClose}>
      <div className="max-h-[90vh] w-full max-w-2xl overflow-y-auto rounded-t-[var(--radius-page)] bg-surface p-5 sm:rounded-[var(--radius-page)]" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center"><h2 className="me-auto text-lg font-bold">{t("savedReplies")}</h2>
          <button type="button" className="btn-icon" onClick={onClose} aria-label={t("cancel")}><X size={18} /></button></div>
        <p className="mt-1 text-sm text-ink-soft">{t("savedRepliesHint")}</p>
        <ul className="mt-4 divide-y divide-line rounded-[var(--radius-card)] border border-line">
          {list.data?.length === 0 && <li className="p-4 text-center text-sm text-ink-faint">{t("noSavedReplies")}</li>}
          {list.data?.map((r) => (
            <li key={r.id} className="flex items-start gap-3 p-3">
              <div className="min-w-0 flex-1">
                <p className="font-semibold" dir="auto">{r.title}</p>
                <p className="truncate text-xs text-ink-faint" dir="auto">{r.mailbox ?? t("everyMailbox")} · {r.body}</p>
              </div>
              <button type="button" className="chip h-8 text-xs" onClick={() => setEdit(r)}>{t("edit")}</button>
              <button type="button" className="btn-icon h-8 w-8 text-danger" aria-label={t("delete")} onClick={() => void remove(r)}><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
        <div className="mt-5 space-y-3 rounded-[var(--radius-card)] bg-canvas p-4">
          <p className="text-sm font-semibold">{edit.id ? t("editReply") : t("newReply")}</p>
          <input className="field" dir="auto" maxLength={120} value={edit.title} placeholder={t("savedReplyName")} onChange={(e) => setEdit({ ...edit, title: e.target.value })} />
          <select className="field" value={edit.mailbox ?? ""} onChange={(e) => setEdit({ ...edit, mailbox: e.target.value || null })}>
            <option value="">{t("everyMailbox")}</option>
            {boxes.map((b) => <option key={b.address} value={b.address}>{b.address}</option>)}
          </select>
          <textarea className="field min-h-32" dir="auto" value={edit.body} placeholder={t("savedReplyBody")} onChange={(e) => setEdit({ ...edit, body: e.target.value })} />
          <div className="flex justify-end gap-2">
            {edit.id && <button type="button" className="btn-ghost" onClick={() => setEdit(blank)}>{t("cancel")}</button>}
            <button type="button" className="btn-primary" disabled={busy || !edit.title.trim() || !edit.body.trim()} onClick={() => void save()}>{t("save")}</button>
          </div>
        </div>
      </div>
    </div>
  );
}

/** One email in the conversation, with its attachments. */
function MessageCard({ m }: { m: Message }) {
  const t = useTranslations("admin.inbox");
  const f = useFormatter();
  return (
    <article className={`rounded-[var(--radius-card)] border bg-surface ${m.direction === "out" ? "border-cobalt/30 sm:ms-10" : "border-line sm:me-10"}`}>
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
