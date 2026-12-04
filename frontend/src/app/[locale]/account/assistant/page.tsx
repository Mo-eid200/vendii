"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bot, Check, Lock, MessageCircleQuestion, Plus, SendHorizontal, Sparkles, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Segmented } from "@/components/motion/Segmented";
import { Switch } from "@/components/motion/Switch";
import { api, ApiError } from "@/lib/api";

interface Faq { q: string; a: string }
interface Cfg {
  enabled: boolean; mode: "when_away" | "always"; name: string; tone: "friendly" | "formal" | "brief";
  greeting: string | null; about: string | null; hours: string | null; policies: string | null; faqs: Faq[];
  handoff_topics: string[]; share_listing_facts: boolean; talk_to_agents: boolean; reply_delay_s: number;
  max_replies_per_conversation: number; replies_sent?: number;
}
interface Turn { from: "you" | "bot"; text: string; handoff?: boolean }

/** Your assistant: answers in your name when you're away, only from what you write here. */
export default function AssistantPage() {
  const t = useTranslations("assistant");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["assistant"], queryFn: () => api<Cfg>("/v1/me/assistant") });
  const [cfg, setCfg] = useState<Cfg | null>(null);
  const [saving, setSaving] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const [topic, setTopic] = useState("");

  useEffect(() => { if (q.data && !cfg) setCfg({ ...q.data, faqs: q.data.faqs ?? [], handoff_topics: q.data.handoff_topics ?? [] }); }, [q.data, cfg]);
  if (!cfg) return <div className="skeleton h-[70vh] rounded-[var(--radius-card)]" />;
  const set = <K extends keyof Cfg>(k: K, v: Cfg[K]) => { setCfg({ ...cfg, [k]: v }); setSaving("idle"); };

  async function save(e?: FormEvent) {
    e?.preventDefault();
    setSaving("saving");
    setError(null);
    try {
      const out = await api<Cfg>("/v1/me/assistant", { method: "PUT", body: { ...cfg, faqs: cfg!.faqs.filter((f) => f.q.trim() && f.a.trim()) } });
      qc.setQueryData(["assistant"], out);
      setSaving("saved");
    } catch (err) {
      setSaving("error");
      setError(err instanceof ApiError ? err.problem.title : t("errorGeneric"));
    }
  }

  return (
    <form onSubmit={save} className="grid gap-6 xl:grid-cols-[1fr_380px]">
      <div className="space-y-6">
        <header className="flex flex-wrap items-start gap-4">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Bot size={24} /></span>
          <div className="min-w-0 flex-1">
            <h1 className="text-[28px] font-bold">{t("title")}</h1>
            <p className="mt-1 max-w-xl text-ink-soft">{t("subtitle")}</p>
          </div>
        </header>

        <section className={`panel flex items-center gap-4 p-5 transition-colors duration-[var(--d-slow)] ${cfg.enabled ? "ring-2 ring-trust/50" : ""}`}>
          <span className={`h-3 w-3 shrink-0 rounded-full ${cfg.enabled ? "animate-pulse bg-trust" : "bg-ink-faint"}`} />
          <div className="min-w-0 flex-1">
            <p className="font-bold">{cfg.enabled ? t("onTitle", { name: cfg.name }) : t("offTitle")}</p>
            <p className="text-sm text-ink-soft">{cfg.enabled ? t("onHint") : t("offHint")}{cfg.replies_sent ? ` ${t("repliesSent", { n: cfg.replies_sent })}` : ""}</p>
          </div>
          <Switch on={cfg.enabled} onChange={(v) => set("enabled", v)} label={t("enable")} />
        </section>

        <Card title={t("behaviour")}>
          <Field label={t("when")}>
            <Segmented value={cfg.mode} onChange={(v) => set("mode", v)} label={t("when")}
                       options={[{ value: "when_away", label: t("mode.when_away") }, { value: "always", label: t("mode.always") }] as const} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("name")}><input className="field" maxLength={40} value={cfg.name} onChange={(e) => set("name", e.target.value)} required /></Field>
            <Field label={t("tone")}>
              <Segmented value={cfg.tone} onChange={(v) => set("tone", v)} label={t("tone")} size="sm"
                         options={(["friendly", "formal", "brief"] as const).map((v) => ({ value: v, label: t(`toneName.${v}`) }))} />
            </Field>
          </div>
          <Field label={t("greeting")} hint={t("greetingHint")}>
            <textarea className="field min-h-20 py-2.5" maxLength={500} value={cfg.greeting ?? ""} onChange={(e) => set("greeting", e.target.value || null)} dir="auto" />
          </Field>
        </Card>

        <Card title={t("knowledge")} hint={t("knowledgeHint")}>
          <Field label={t("about")} hint={t("aboutHint")}>
            <textarea className="field min-h-28 py-2.5" maxLength={3000} value={cfg.about ?? ""} onChange={(e) => set("about", e.target.value || null)} dir="auto" />
          </Field>
          <Field label={t("hours")} hint={t("hoursHint")}>
            <input className="field" maxLength={300} value={cfg.hours ?? ""} onChange={(e) => set("hours", e.target.value || null)} dir="auto" />
          </Field>
          <Field label={t("policies")} hint={t("policiesHint")}>
            <textarea className="field min-h-24 py-2.5" maxLength={3000} value={cfg.policies ?? ""} onChange={(e) => set("policies", e.target.value || null)} dir="auto" />
          </Field>
          <div>
            <p className="label">{t("faqs")}</p>
            <ul className="space-y-3">
              {cfg.faqs.map((f, i) => (
                <li key={i} className="appear grid gap-2 rounded-[var(--radius-control)] bg-canvas p-3 sm:grid-cols-[1fr_1.4fr_auto]">
                  <input className="field h-10 text-sm" placeholder={t("faqQ")} value={f.q} maxLength={300} dir="auto"
                         onChange={(e) => set("faqs", cfg.faqs.map((x, j) => (j === i ? { ...x, q: e.target.value } : x)))} aria-label={t("faqQ")} />
                  <input className="field h-10 text-sm" placeholder={t("faqA")} value={f.a} maxLength={1000} dir="auto"
                         onChange={(e) => set("faqs", cfg.faqs.map((x, j) => (j === i ? { ...x, a: e.target.value } : x)))} aria-label={t("faqA")} />
                  <button type="button" className="btn-icon" aria-label={t("remove")} onClick={() => set("faqs", cfg.faqs.filter((_, j) => j !== i))}><Trash2 size={17} /></button>
                </li>
              ))}
            </ul>
            {cfg.faqs.length < 40 && (
              <button type="button" className="chip mt-3" onClick={() => set("faqs", [...cfg.faqs, { q: "", a: "" }])}><Plus size={15} /> {t("addFaq")}</button>
            )}
          </div>
        </Card>

        <Card title={t("limits")} hint={t("limitsHint")}>
          <div>
            <p className="label">{t("handoff")}</p>
            <p className="hint -mt-1 mb-2">{t("handoffHint")}</p>
            <div className="flex flex-wrap gap-1.5">
              {cfg.handoff_topics.map((h) => (
                <button key={h} type="button" className="chip appear" onClick={() => set("handoff_topics", cfg.handoff_topics.filter((x) => x !== h))}>{h} ×</button>
              ))}
              <input className="field h-9 w-44 text-sm" value={topic} placeholder={t("addTopic")} maxLength={40}
                     onChange={(e) => setTopic(e.target.value)}
                     onKeyDown={(e) => {
                       if (e.key === "Enter" && topic.trim()) { e.preventDefault(); set("handoff_topics", [...new Set([...cfg.handoff_topics, topic.trim()])]); setTopic(""); }
                     }} />
            </div>
          </div>
          <Row title={t("shareFacts")} hint={t("shareFactsHint")}><Switch on={cfg.share_listing_facts} onChange={(v) => set("share_listing_facts", v)} label={t("shareFacts")} /></Row>
          <Row title={t("talkToAgents")} hint={t("talkToAgentsHint")}><Switch on={cfg.talk_to_agents} onChange={(v) => set("talk_to_agents", v)} label={t("talkToAgents")} /></Row>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("delay", { s: cfg.reply_delay_s })} hint={t("delayHint")}>
              <input type="range" min={0} max={300} step={5} value={cfg.reply_delay_s} onChange={(e) => set("reply_delay_s", Number(e.target.value))} className="w-full accent-[var(--cobalt)]" />
            </Field>
            <Field label={t("maxReplies", { n: cfg.max_replies_per_conversation })} hint={t("maxRepliesHint")}>
              <input type="range" min={1} max={40} value={cfg.max_replies_per_conversation} onChange={(e) => set("max_replies_per_conversation", Number(e.target.value))} className="w-full accent-[var(--cobalt)]" />
            </Field>
          </div>
          <ul className="space-y-1.5 rounded-[var(--radius-control)] bg-canvas p-4 text-sm text-ink-soft">
            {(["never1", "never2", "never3", "never4"] as const).map((k) => (
              <li key={k} className="flex gap-2"><Lock size={15} className="mt-0.5 shrink-0 text-trust" /> {t(k)}</li>
            ))}
          </ul>
        </Card>

        <div className="sticky bottom-3 z-10 flex items-center gap-3 rounded-[var(--radius-card)] bg-surface/90 p-3 shadow-[var(--shadow-float)] ring-1 ring-line backdrop-blur-md">
          <p className="min-w-0 flex-1 text-sm text-ink-soft" role="status">
            {saving === "saved" ? <span className="appear inline-flex items-center gap-1.5 font-semibold text-trust"><Check size={16} /> {t("saved")}</span>
              : saving === "error" ? <span className="text-danger">{error}</span> : t("saveHint")}
          </p>
          <button type="submit" className="btn-primary" disabled={saving === "saving"}>{saving === "saving" ? t("saving") : t("save")}</button>
        </div>
      </div>

      <TryIt name={cfg.name} dirty={saving !== "saved" && JSON.stringify(cfg) !== JSON.stringify(q.data)} />
    </form>
  );
}

function TryIt({ name, dirty }: { name: string; dirty: boolean }) {
  const t = useTranslations("assistant");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  async function ask() {
    const m = text.trim();
    if (!m) return;
    setTurns((x) => [...x, { from: "you", text: m }]);
    setText("");
    setBusy(true);
    try {
      const r = await api<{ reply: string; handoff: boolean }>("/v1/me/assistant/preview", { method: "POST", body: { message: m } });
      setTurns((x) => [...x, { from: "bot", text: r.reply, handoff: r.handoff }]);
    } catch {
      setTurns((x) => [...x, { from: "bot", text: t("errorGeneric") }]);
    } finally {
      setBusy(false);
    }
  }
  return (
    <aside className="xl:sticky xl:top-24 xl:self-start">
      <div className="panel flex h-[560px] flex-col overflow-hidden">
        <div className="flex items-center gap-2 border-b border-line px-4 py-3">
          <Sparkles size={17} className="text-cobalt" />
          <p className="font-bold">{t("tryTitle")}</p>
          <span className="ms-auto text-xs text-ink-faint">{t("tryNothingSent")}</span>
        </div>
        {dirty && <p className="bg-signal-tint px-4 py-2 text-xs">{t("trySaveFirst")}</p>}
        <ol className="min-h-0 flex-1 space-y-2 overflow-y-auto p-4">
          {turns.length === 0 && (
            <li className="flex flex-col items-center gap-2 py-10 text-center text-sm text-ink-soft">
              <MessageCircleQuestion size={24} /> {t("tryEmpty")}
              <span className="flex flex-wrap justify-center gap-1.5 pt-2">
                {(["s1", "s2", "s3"] as const).map((k) => (
                  <button key={k} type="button" className="chip" onClick={() => setText(t(`sample.${k}`))}>{t(`sample.${k}`)}</button>
                ))}
              </span>
            </li>
          )}
          {turns.map((x, i) => (
            <li key={i} className={`bubble-in flex flex-col ${x.from === "you" ? "items-end" : "items-start"}`}>
              {x.from === "bot" && <span className="mb-1 inline-flex items-center gap-1 text-xs font-semibold text-cobalt"><Bot size={13} /> {name}</span>}
              <p className={`max-w-[85%] whitespace-pre-wrap rounded-2xl px-3.5 py-2 text-[15px] ${x.from === "you" ? "bg-cobalt text-on-cobalt" : "bg-canvas ring-1 ring-cobalt/30"}`} dir="auto">{x.text}</p>
              {x.handoff && <span className="mt-1 text-xs text-ink-faint">{t("tryHandoff")}</span>}
            </li>
          ))}
          {busy && <li className="text-ink-soft"><span className="inline-flex gap-1"><span className="typing-dot" /><span className="typing-dot" /><span className="typing-dot" /></span></li>}
        </ol>
        <div className="flex gap-2 border-t border-line p-3">
          <input className="field flex-1" value={text} onChange={(e) => setText(e.target.value)} placeholder={t("tryPlaceholder")} dir="auto"
                 onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void ask(); } }} aria-label={t("tryPlaceholder")} />
          <button type="button" className="btn-primary h-11 w-11 p-0" onClick={() => void ask()} aria-label={t("trySend")} disabled={busy}>
            <SendHorizontal size={18} className="rtl:-scale-x-100" />
          </button>
        </div>
      </div>
    </aside>
  );
}

function Card({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="panel space-y-5 p-5 sm:p-6">
      <div><h2 className="text-lg font-bold">{title}</h2>{hint && <p className="mt-0.5 text-sm text-ink-soft">{hint}</p>}</div>
      {children}
    </section>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <div><p className="label">{label}</p>{hint && <p className="hint -mt-1 mb-2">{hint}</p>}{children}</div>;
}

function Row({ title, hint, children }: { title: string; hint: string; children: ReactNode }) {
  return (
    <div className="flex items-start gap-4">
      <div className="min-w-0 flex-1"><p className="font-semibold">{title}</p><p className="text-sm text-ink-soft">{hint}</p></div>
      {children}
    </div>
  );
}
