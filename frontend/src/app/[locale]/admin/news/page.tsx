"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Eye, FlaskConical, Newspaper, Plus, Save, Send, Trash2, UsersRound } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { ProblemNote } from "@/components/billing/bits";
import { api } from "@/lib/api";

const LANGS = ["en", "sq", "it", "ar"] as const;
type Lang = (typeof LANGS)[number];
interface Version { subject: string; preheader: string; title: string; body: string; cta_label: string }
interface Audience { account: "all" | "individual" | "business"; country: string | null; locales: string[] }
interface Broadcast {
  id: string; name: string; content: Partial<Record<Lang, Version>>; cta_url: string | null; audience: Audience;
  status: "draft" | "sending" | "sent" | "cancelled"; total: number; sent: number; failed: number; skipped: number;
  created_at: string; started_at: string | null; finished_at: string | null;
}
interface Draft { id?: string; name: string; content: Partial<Record<Lang, Version>>; cta_url: string; audience: Audience }

const EMPTY: Version = { subject: "", preheader: "", title: "", body: "", cta_label: "" };
const NEW: Draft = { name: "", content: { en: { ...EMPTY } }, cta_url: "", audience: { account: "all", country: null, locales: [] } };
const TONE: Record<Broadcast["status"], string> = {
  draft: "bg-ink/10 text-ink-soft", sending: "bg-amber-100 text-amber-800", sent: "bg-emerald-100 text-emerald-800",
  cancelled: "bg-rose-100 text-rose-800",
};

/**
 * Announcements by email: VENDII news and offers. Only people who turned news on in their email settings get them,
 * each in their own language, with a one-click way out. Send a test to yourself before sending to everyone.
 */
export default function AdminNewsPage() {
  const t = useTranslations("newsAdmin");
  const f = useFormatter();
  const qc = useQueryClient();
  const list = useQuery({
    queryKey: ["admin-news"], queryFn: () => api<{ items: Broadcast[] }>("/v1/admin/news"),
    refetchInterval: (q) => (q.state.data?.items.some((b) => b.status === "sending") ? 10_000 : false),
  });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [lang, setLang] = useState<Lang>("en");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [preview, setPreview] = useState<{ html: string; subject: string } | null>(null);
  const [count, setCount] = useState<number | null>(null);

  const editing = draft !== null;
  const audienceKey = JSON.stringify(draft?.audience ?? null);
  useEffect(() => {
    if (!draft) return;
    let live = true;
    const timer = setTimeout(() => {
      api<{ count: number }>("/v1/admin/news/audience", { method: "POST", body: draft.audience })
        .then((r) => live && setCount(r.count)).catch(() => live && setCount(null));
    }, 300);
    return () => { live = false; clearTimeout(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [audienceKey, editing]);

  function open(b?: Broadcast) {
    setError(null); setNote(null); setPreview(null); setLang("en");
    setDraft(b ? { id: b.id, name: b.name, content: b.content, cta_url: b.cta_url ?? "", audience: b.audience } : structuredClone(NEW));
  }

  function setVersion(patch: Partial<Version>) {
    if (!draft) return;
    setDraft({ ...draft, content: { ...draft.content, [lang]: { ...EMPTY, ...draft.content[lang], ...patch } } });
  }

  async function run<T>(key: string, fn: () => Promise<T>): Promise<T | undefined> {
    setBusy(key); setError(null); setNote(null);
    try {
      return await fn();
    } catch (e) {
      setError(e);
      return undefined;
    } finally {
      setBusy(null);
    }
  }

  function payload(d: Draft) {
    const content = Object.fromEntries(Object.entries(d.content).filter(([, v]) => v && (v.subject.trim() || v.body.trim())));
    return { name: d.name, content, cta_url: d.cta_url.trim() || null, audience: d.audience };
  }

  async function save(): Promise<string | undefined> {
    if (!draft) return undefined;
    const saved = await run("save", () => draft.id
      ? api<Broadcast>(`/v1/admin/news/${draft.id}`, { method: "PUT", body: payload(draft) })
      : api<Broadcast>("/v1/admin/news", { method: "POST", body: payload(draft) }));
    if (!saved) return undefined;
    setDraft({ ...draft, id: saved.id });
    await qc.invalidateQueries({ queryKey: ["admin-news"] });
    return saved.id;
  }

  async function showPreview() {
    const id = await save();
    if (!id) return;
    const p = await run("preview", () => api<{ html: string; subject: string }>(`/v1/admin/news/${id}/preview?locale=${lang}`));
    if (p) setPreview(p);
  }

  async function test() {
    const id = await save();
    if (!id) return;
    const r = await run("test", () => api<{ sent_to: string }>(`/v1/admin/news/${id}/test?locale=${lang}`, { method: "POST" }));
    if (r) setNote(t("testSent", { email: r.sent_to }));
  }

  async function send() {
    const id = await save();
    if (!id || !window.confirm(t("sendConfirm", { count: count ?? 0 }))) return;
    const r = await run("send", () => api<Broadcast>(`/v1/admin/news/${id}/send`, { method: "POST" }));
    if (r) { setDraft(null); await qc.invalidateQueries({ queryKey: ["admin-news"] }); }
  }

  async function cancel(b: Broadcast) {
    if (!window.confirm(t("cancelConfirm"))) return;
    await run(`cancel-${b.id}`, () => api(`/v1/admin/news/${b.id}/cancel`, { method: "POST" }));
    await qc.invalidateQueries({ queryKey: ["admin-news"] });
  }

  async function remove(b: Broadcast) {
    if (!window.confirm(t("deleteConfirm"))) return;
    await run(`delete-${b.id}`, () => api(`/v1/admin/news/${b.id}`, { method: "DELETE" }));
    if (draft?.id === b.id) setDraft(null);
    await qc.invalidateQueries({ queryKey: ["admin-news"] });
  }

  const v = draft ? { ...EMPTY, ...draft.content[lang] } : EMPTY;
  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><Newspaper size={22} /> {t("title")}</h1>
          <p className="mt-1 max-w-2xl text-sm text-ink-soft">{t("subtitle")}</p>
        </div>
        {!draft && <button type="button" className="btn-primary h-10" onClick={() => open()}><Plus size={16} /> {t("new")}</button>}
      </header>

      <ProblemNote error={error ?? list.error} fallback={t("failed")} />
      {note && <p className="rounded-lg bg-trust-tint p-3 text-sm text-trust" role="status">{note}</p>}

      {draft && (
        <section className="panel space-y-5 p-5">
          <label className="block">
            <span className="label">{t("name")}</span>
            <input className="field" value={draft.name} maxLength={120} placeholder={t("namePlaceholder")}
                   onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
            <span className="hint">{t("nameHint")}</span>
          </label>

          <div>
            <p className="label">{t("versions")}</p>
            <div className="mb-3 flex flex-wrap gap-2" role="tablist">
              {LANGS.map((l) => (
                <button key={l} type="button" role="tab" aria-selected={lang === l} onClick={() => setLang(l)}
                        className={`chip ${lang === l ? "chip-on" : ""}`}>
                  {t(`lang.${l}`)}{draft.content[l]?.subject ? " ✓" : ""}
                </button>
              ))}
            </div>
            <p className="hint mb-3">{t("versionsHint")}</p>
            <div className="grid gap-4 sm:grid-cols-2" dir={lang === "ar" ? "rtl" : "ltr"}>
              <label className="block">
                <span className="label">{t("subject")}</span>
                <input className="field" value={v.subject} maxLength={150} onChange={(e) => setVersion({ subject: e.target.value })} />
              </label>
              <label className="block">
                <span className="label">{t("preheader")}</span>
                <input className="field" value={v.preheader} maxLength={200} onChange={(e) => setVersion({ preheader: e.target.value })} />
              </label>
              <label className="block sm:col-span-2">
                <span className="label">{t("headline")}</span>
                <input className="field" value={v.title} maxLength={150} placeholder={v.subject}
                       onChange={(e) => setVersion({ title: e.target.value })} />
              </label>
              <label className="block sm:col-span-2">
                <span className="label">{t("body")}</span>
                <textarea className="field min-h-48" value={v.body} maxLength={8000} onChange={(e) => setVersion({ body: e.target.value })} />
                <span className="hint">{t("bodyHint")}</span>
              </label>
              <label className="block">
                <span className="label">{t("buttonLabel")}</span>
                <input className="field" value={v.cta_label} maxLength={40} onChange={(e) => setVersion({ cta_label: e.target.value })} />
              </label>
            </div>
          </div>

          <label className="block">
            <span className="label">{t("buttonLink")}</span>
            <input className="field" dir="ltr" value={draft.cta_url} maxLength={500} placeholder="/cars"
                   onChange={(e) => setDraft({ ...draft, cta_url: e.target.value })} />
            <span className="hint">{t("buttonLinkHint")}</span>
          </label>

          <fieldset className="space-y-3">
            <legend className="label flex items-center gap-2"><UsersRound size={16} /> {t("audience")}</legend>
            <div className="flex flex-wrap gap-2">
              {(["all", "individual", "business"] as const).map((a) => (
                <button key={a} type="button" onClick={() => setDraft({ ...draft, audience: { ...draft.audience, account: a } })}
                        className={`chip ${draft.audience.account === a ? "chip-on" : ""}`}>{t(`account.${a}`)}</button>
              ))}
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <label className="block">
                <span className="label">{t("country")}</span>
                <input className="field uppercase" dir="ltr" value={draft.audience.country ?? ""} maxLength={2} placeholder="AL"
                       onChange={(e) => setDraft({ ...draft, audience: { ...draft.audience, country: e.target.value.toUpperCase() || null } })} />
                <span className="hint">{t("countryHint")}</span>
              </label>
              <div>
                <span className="label">{t("languages")}</span>
                <div className="flex flex-wrap gap-2">
                  {LANGS.map((l) => {
                    const on = draft.audience.locales.includes(l);
                    return (
                      <button key={l} type="button" className={`chip ${on ? "chip-on" : ""}`}
                              onClick={() => setDraft({ ...draft, audience: { ...draft.audience,
                                locales: on ? draft.audience.locales.filter((x) => x !== l) : [...draft.audience.locales, l] } })}>
                        {t(`lang.${l}`)}
                      </button>
                    );
                  })}
                </div>
                <span className="hint">{t("languagesHint")}</span>
              </div>
            </div>
            <p className="text-sm font-semibold">{count == null ? t("counting") : t("reach", { count })}</p>
            <p className="hint">{t("consent")}</p>
          </fieldset>

          <div className="flex flex-wrap gap-2 border-t border-line pt-4">
            <button type="button" className="btn-outline h-10" disabled={!!busy} onClick={() => void save()}><Save size={16} /> {t("save")}</button>
            <button type="button" className="btn-outline h-10" disabled={!!busy} onClick={() => void showPreview()}><Eye size={16} /> {t("preview")}</button>
            <button type="button" className="btn-outline h-10" disabled={!!busy} onClick={() => void test()}><FlaskConical size={16} /> {t("test")}</button>
            <button type="button" className="btn-primary h-10" disabled={!!busy || !count} onClick={() => void send()}><Send size={16} /> {t("send")}</button>
            <button type="button" className="btn-ghost h-10 ms-auto" onClick={() => setDraft(null)}>{t("close")}</button>
          </div>

          {preview && (
            <div className="space-y-2">
              <p className="text-sm"><span className="text-ink-soft">{t("subject")}:</span> <b>{preview.subject}</b></p>
              <iframe title={t("preview")} srcDoc={preview.html} sandbox="" className="h-[760px] w-full rounded-xl border border-line bg-[#0c0d10]" />
            </div>
          )}
        </section>
      )}

      <section className="panel overflow-x-auto">
        {list.isLoading && <div className="skeleton h-40" />}
        {list.data && list.data.items.length === 0 && <p className="p-8 text-center text-sm text-ink-soft">{t("empty")}</p>}
        {list.data && list.data.items.length > 0 && (
          <table className="w-full min-w-[680px] text-sm">
            <thead>
              <tr className="border-b border-ink/10 text-xs uppercase tracking-wide text-ink-soft">
                <th className="px-4 py-2 text-start">{t("name")}</th>
                <th className="px-4 py-2 text-start">{t("statusCol")}</th>
                <th className="px-4 py-2 text-start">{t("progress")}</th>
                <th className="px-4 py-2 text-start">{t("when")}</th>
                <th className="px-4 py-2" />
              </tr>
            </thead>
            <tbody>
              {list.data.items.map((b) => (
                <tr key={b.id} className="border-b border-ink/5 align-top">
                  <td className="px-4 py-2.5">
                    <p className="font-semibold">{b.name}</p>
                    <p className="text-xs text-ink-soft">{Object.keys(b.content).map((l) => t(`lang.${l}`)).join(" · ")}</p>
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${TONE[b.status]}`}>{t(`status.${b.status}`)}</span>
                  </td>
                  <td className="px-4 py-2.5 tabular">
                    {b.status === "draft" ? "–" : t("counts", { sent: b.sent, total: b.total, failed: b.failed, skipped: b.skipped })}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink-soft">
                    {f.dateTime(new Date(b.started_at ?? b.created_at), { dateStyle: "short", timeStyle: "short" })}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-end">
                    {b.status === "draft" && (
                      <>
                        <button type="button" className="btn-ghost text-xs" onClick={() => open(b)}>{t("edit")}</button>
                        <button type="button" className="btn-ghost text-xs text-danger" disabled={!!busy} onClick={() => void remove(b)}>
                          <Trash2 size={14} /> {t("delete")}
                        </button>
                      </>
                    )}
                    {b.status === "sending" && (
                      <button type="button" className="btn-ghost text-xs text-danger" disabled={!!busy} onClick={() => void cancel(b)}>
                        <Ban size={14} /> {t("stop")}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  );
}
