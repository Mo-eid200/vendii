"use client";

import { useQueryClient } from "@tanstack/react-query";
import { Check, Settings2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Collapse } from "@/components/motion/Collapse";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { useMyPresence, type MyPresence } from "@/lib/live";

const MODES = [
  { mode: "auto", dot: "bg-trust" },
  { mode: "away", dot: "bg-signal" },
  { mode: "busy", dot: "bg-danger" },
  { mode: "invisible", dot: "bg-ink-faint" },
] as const;

const EMOJIS = ["🏡", "🚗", "📞", "✈️", "🍽️", "🤝", "📅", "🌙"];
const CLEAR = [
  { key: "1h", ms: 3_600_000 }, { key: "4h", ms: 14_400_000 }, { key: "today", ms: -1 }, { key: "never", ms: 0 },
] as const;

/** Online / away / busy / invisible, and a short custom status that clears itself. */
export function StatusPicker() {
  const t = useTranslations("status");
  const qc = useQueryClient();
  const me = useMyPresence();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState("");
  const [emoji, setEmoji] = useState<string | null>(null);
  const [clear, setClear] = useState<(typeof CLEAR)[number]["key"]>("today");
  const p = me.data;

  async function save(body: Record<string, unknown>) {
    const out = await api<MyPresence>("/v1/me/presence", { method: "PUT", body });
    qc.setQueryData(["me-presence"], out);
  }
  async function submit(e: FormEvent) {
    e.preventDefault();
    const c = CLEAR.find((x) => x.key === clear)!;
    const until = c.ms === 0 ? null : c.ms < 0 ? new Date(new Date().setHours(23, 59, 59, 0)).toISOString() : new Date(Date.now() + c.ms).toISOString();
    await save({ status_text: text.trim() || null, status_emoji: emoji, status_until: until });
    setEditing(false);
  }

  return (
    <div className="px-2 py-1">
      <div role="radiogroup" aria-label={t("title")} className="grid grid-cols-2 gap-1">
        {MODES.map((m) => (
          <button key={m.mode} type="button" role="radio" aria-checked={p?.mode === m.mode} onClick={() => void save({ mode: m.mode })}
                  className={`flex items-center gap-2 rounded-[10px] px-2.5 py-2 text-sm transition-colors ${p?.mode === m.mode ? "bg-cobalt-tint font-semibold" : "hover:bg-canvas"}`}>
            <span className={`h-2.5 w-2.5 rounded-full ${m.dot}`} /> {t(`mode.${m.mode}`)}
          </button>
        ))}
      </div>
      {p?.status_text || p?.status_emoji ? (
        <div className="mt-1.5 flex items-center gap-2 rounded-[10px] bg-canvas px-2.5 py-2 text-sm">
          <span>{p.status_emoji}</span>
          <span className="min-w-0 flex-1 truncate">{p.status_text}</span>
          <button type="button" aria-label={t("clear")} className="text-ink-faint hover:text-ink" onClick={() => void save({ clear_status: true })}><X size={15} /></button>
        </div>
      ) : (
        <button type="button" onClick={() => setEditing((v) => !v)} aria-expanded={editing}
                className="mt-1.5 w-full rounded-[10px] px-2.5 py-2 text-start text-sm text-ink-soft hover:bg-canvas">{t("setStatus")}</button>
      )}
      <Collapse open={editing}>
        <form onSubmit={submit} className="space-y-2 px-1 pb-2 pt-1">
          <div className="flex flex-wrap gap-1">
            {EMOJIS.map((e) => (
              <button key={e} type="button" onClick={() => setEmoji(emoji === e ? null : e)} aria-pressed={emoji === e}
                      className={`h-8 w-8 rounded-full text-base transition ${emoji === e ? "scale-110 bg-cobalt-tint ring-1 ring-cobalt" : "hover:bg-canvas"}`}>{e}</button>
            ))}
          </div>
          <input className="field h-10 text-sm" maxLength={80} value={text} onChange={(e) => setText(e.target.value)} placeholder={t("placeholder")} />
          <div className="flex flex-wrap gap-1 text-xs">
            {CLEAR.map((c) => (
              <button key={c.key} type="button" onClick={() => setClear(c.key)} aria-pressed={clear === c.key}
                      className={`rounded-full px-2.5 py-1 ${clear === c.key ? "bg-ink text-on-ink" : "bg-canvas text-ink-soft"}`}>{t(`clearAfter.${c.key}`)}</button>
            ))}
          </div>
          <button type="submit" className="btn-primary h-9 w-full text-sm"><Check size={15} /> {t("save")}</button>
        </form>
      </Collapse>
      <Link href="/account/communications" className="mt-1 flex items-center gap-2 rounded-[10px] px-2.5 py-2 text-sm text-ink-soft hover:bg-canvas">
        <Settings2 size={15} /> {t("settings")}
      </Link>
    </div>
  );
}
