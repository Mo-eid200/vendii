"use client";

import { ImagePlus, Loader2, Paperclip, Send } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import { uploadImage } from "@/lib/media";

export interface MarketingMessage { id: string; author: "customer" | "staff" | "system"; body: string; asset_id: string | null; created_at: string }

export interface MarketingOrder {
  id: string; public_code: string; kind: "banner" | "service" | "inquiry"; plan_key: string | null; placement_key: string | null;
  service_key: string | null; with_design: boolean; starts_at: string | null; ends_at: string | null; link_url: string | null;
  headline: string | null; brief: string | null; currency: string; total: number; status: string; paid_at: string | null;
  due_at: string | null; delivered_at: string | null; deliverable_url: string | null; staff_unread: number; customer_unread: number;
  created_at: string; business?: string; messages?: MarketingMessage[];
}

const STATUS_TONE: Record<string, string> = {
  open: "bg-signal-tint text-ink", pending_payment: "bg-signal-tint text-ink", in_design: "bg-cobalt-tint text-cobalt",
  in_progress: "bg-cobalt-tint text-cobalt", scheduled: "bg-cobalt-tint text-cobalt", live: "bg-trust-tint text-trust",
  delivered: "bg-trust-tint text-trust", ended: "bg-canvas text-ink-soft", cancelled: "bg-canvas text-ink-soft",
};

export function StatusBadge({ status }: { status: string }) {
  const t = useTranslations("marketing.status");
  return <span className={`badge h-6 px-2.5 text-xs ${STATUS_TONE[status] ?? "bg-canvas text-ink-soft"}`}>{t(status)}</span>;
}

/** Upload one banner image (a public ad creative) and show it at the slot's proportions. */
export function ArtworkDrop({ label, ratio, value, onChange }: {
  label: string; ratio: string; value: { id: string; url: string } | null; onChange(v: { id: string; url: string } | null): void;
}) {
  const t = useTranslations("marketing.form");
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);

  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true); setError(false);
    try {
      const r = await uploadImage(file, "ad_creative", api);
      onChange({ id: r.asset_id, url: r.urls.full_1600 ?? r.urls.card_640 ?? URL.createObjectURL(file) });
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div>
      <p className="label">{label}</p>
      <button type="button" onClick={() => input.current?.click()} style={{ aspectRatio: ratio }}
              className={`relative flex w-full items-center justify-center overflow-hidden rounded-[var(--radius-control)] border-2 border-dashed transition ${error ? "border-danger" : "border-line-strong hover:border-cobalt"} bg-canvas`}>
        {value ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={value.url} alt="" className="absolute inset-0 h-full w-full object-cover" />
        ) : busy ? (
          <span className="inline-flex items-center gap-2 text-sm text-ink-soft"><Loader2 size={16} className="animate-spin" /> {t("uploading")}</span>
        ) : (
          <span className="inline-flex items-center gap-2 text-sm font-semibold text-cobalt"><ImagePlus size={18} /> {label}</span>
        )}
        {value && <span className="absolute bottom-2 end-2 rounded-full bg-black/55 px-3 py-1 text-xs font-semibold text-white">{t("replace")}</span>}
      </button>
      <input ref={input} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
             onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
      <p className="mt-1 text-xs text-ink-faint">{t("uploadHint")}</p>
    </div>
  );
}

/** The conversation on one order: the business and VENDII's marketing desk. */
export function OrderThread({ messages, side, onSend }: {
  messages: MarketingMessage[]; side: "customer" | "staff"; onSend(body: string, assetId: string | null): Promise<void>;
}) {
  const t = useTranslations("marketing");
  const f = useFormatter();
  const [text, setText] = useState("");
  const [sending, setSending] = useState(false);
  const [attachment, setAttachment] = useState<{ id: string; url: string } | null>(null);
  const [uploading, setUploading] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [messages.length]);

  async function send() {
    const body = text.trim() || (attachment ? "📎" : "");
    if (!body) return;
    setSending(true);
    try {
      await onSend(body, attachment?.id ?? null);
      setText(""); setAttachment(null);
    } finally {
      setSending(false);
    }
  }

  async function attach(fileObj: File | undefined) {
    if (!fileObj) return;
    setUploading(true);
    try {
      const r = await uploadImage(fileObj, "ad_creative", api);
      setAttachment({ id: r.asset_id, url: r.urls.card_640 ?? URL.createObjectURL(fileObj) });
    } finally {
      setUploading(false);
    }
  }

  const who = (m: MarketingMessage) => (m.author === "system" ? null : m.author === side ? t("you") : m.author === "staff" ? t("team") : t("desk.business"));

  return (
    <section className="panel flex flex-col">
      <h2 className="border-b border-line px-5 py-3 font-semibold">{t("chatTitle")}</h2>
      <div className="max-h-[460px] min-h-40 space-y-3 overflow-y-auto px-5 py-4">
        {messages.map((m) => m.author === "system" ? (
          <p key={m.id} className="mx-auto w-fit max-w-[90%] rounded-full bg-canvas px-4 py-1.5 text-center text-xs text-ink-soft">
            {t.has(`system.${m.body}`) ? t(`system.${m.body}`) : m.body}
          </p>
        ) : (
          <div key={m.id} className={`flex ${m.author === side ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[80%] rounded-2xl px-4 py-2.5 ${m.author === side ? "bg-cobalt text-on-cobalt" : "bg-canvas"}`}>
              <p className={`text-[11px] font-semibold ${m.author === side ? "text-white/70" : "text-ink-faint"}`}>
                {who(m)} · {f.dateTime(new Date(m.created_at), { dateStyle: "medium", timeStyle: "short" })}
              </p>
              <p className="whitespace-pre-wrap text-[15px]" dir="auto">{m.body}</p>
              {m.asset_id && <p className="mt-1 inline-flex items-center gap-1 text-xs opacity-80"><Paperclip size={12} /> {t("attach")}</p>}
            </div>
          </div>
        ))}
        <div ref={end} />
      </div>
      <div className="border-t border-line p-3">
        {attachment && (
          // eslint-disable-next-line @next/next/no-img-element
          <img src={attachment.url} alt="" className="mb-2 h-16 rounded-lg object-cover" />
        )}
        <div className="flex items-end gap-2">
          <button type="button" className="btn-icon" aria-label={t("attach")} onClick={() => file.current?.click()} disabled={uploading}>
            {uploading ? <Loader2 size={18} className="animate-spin" /> : <Paperclip size={18} />}
          </button>
          <textarea className="field min-h-11 flex-1 resize-none py-2.5" rows={1} value={text} placeholder={t("chatPlaceholder")} dir="auto"
                    onChange={(e) => setText(e.target.value)}
                    onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void send(); } }} />
          <button type="button" className="btn-primary h-11 w-11 p-0" aria-label={t("send")} onClick={() => void send()} disabled={sending}>
            {sending ? <Loader2 size={18} className="animate-spin" /> : <Send size={18} className="rtl:-scale-x-100" />}
          </button>
        </div>
        <input ref={file} type="file" accept="image/*" className="hidden" onChange={(e) => { void attach(e.target.files?.[0]); e.target.value = ""; }} />
      </div>
    </section>
  );
}
