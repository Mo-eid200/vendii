"use client";

import { FileText, Image as ImageIcon, MapPin, Mic, Paperclip, SendHorizontal, Square, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { sendTyping } from "@/lib/live";
import { usePresence as usePresenceAnim } from "@/lib/motion";
import { clockOf } from "./Attachments";

export type Outgoing =
  | { kind: "text"; body: string }
  | { kind: "image"; files: File[]; body?: string }
  | { kind: "document"; files: File[]; body?: string }
  | { kind: "voice"; blob: Blob; mime: string; durationMs: number }
  | { kind: "location"; lat: number; lng: number };

const MAX_FILE = 25 * 1024 * 1024;
const DOC_ACCEPT = ".pdf,.doc,.docx,.xls,.xlsx,.txt,application/pdf";

/**
 * The message bar: text that grows with you, attachments (photos, documents, your location), and voice notes.
 * When the box is empty the send button becomes a microphone, like the messengers people already use.
 */
export function Composer({ conversationId, onSend, suggestions = [] }: {
  conversationId: string; onSend(m: Outgoing): void; suggestions?: string[];
}) {
  const t = useTranslations("inbox");
  const [text, setText] = useState("");
  const [menu, setMenu] = useState(false);
  const menuP = usePresenceAnim(menu);
  const [notice, setNotice] = useState<string | null>(null);
  const area = useRef<HTMLTextAreaElement>(null);
  const photoInput = useRef<HTMLInputElement>(null);
  const docInput = useRef<HTMLInputElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const draftKey = `vendii:draft:${conversationId}`;
  const rec = useRecorder();

  useEffect(() => { // drafts survive switching conversations and reloads
    try { setText(localStorage.getItem(draftKey) ?? ""); } catch { /* storage blocked */ }
  }, [draftKey]);
  useEffect(() => {
    try { if (text) localStorage.setItem(draftKey, text); else localStorage.removeItem(draftKey); } catch { /* storage blocked */ }
    const el = area.current;
    if (el) { el.style.height = "auto"; el.style.height = `${Math.min(el.scrollHeight, 160)}px`; }
  }, [text, draftKey]);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => !menuRef.current?.contains(e.target as Node) && setMenu(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menu]);
  useEffect(() => {
    if (!notice) return;
    const id = setTimeout(() => setNotice(null), 4000);
    return () => clearTimeout(id);
  }, [notice]);

  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const body = text.trim();
    if (!body) return;
    onSend({ kind: "text", body });
    setText("");
    area.current?.focus();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };
  const pickFiles = (kind: "image" | "document", list: FileList | null) => {
    const files = [...(list ?? [])];
    if (!files.length) return;
    if (files.some((f) => f.size > MAX_FILE)) return setNotice(t("tooBig"));
    const caption = text.trim() || undefined;
    onSend({ kind, files: files.slice(0, 10), body: caption });
    if (caption) setText("");
  };
  const shareLocation = () => {
    setMenu(false);
    if (!navigator.geolocation) return setNotice(t("noLocation"));
    navigator.geolocation.getCurrentPosition(
      (p) => onSend({ kind: "location", lat: p.coords.latitude, lng: p.coords.longitude }),
      () => setNotice(t("noLocation")),
      { enableHighAccuracy: true, timeout: 10_000 },
    );
  };
  const finishVoice = async () => {
    const out = await rec.stop();
    if (out && out.durationMs > 700) onSend({ kind: "voice", ...out });
  };

  const hasText = Boolean(text.trim());
  const item = "flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-start text-[15px] hover:bg-canvas";

  return (
    <div className="border-t border-line bg-surface">
      {suggestions.length > 0 && !hasText && !rec.recording && (
        <div className="scroller gap-2 px-3 pt-2.5">
          {suggestions.map((s) => (
            <button key={s} type="button" onClick={() => onSend({ kind: "text", body: s })}
                    className="h-9 shrink-0 rounded-full border border-cobalt/30 bg-cobalt-tint/60 px-3.5 text-sm font-medium text-cobalt-strong hover:bg-cobalt-tint">
              {s}
            </button>
          ))}
        </div>
      )}
      {notice && <p role="status" className="mx-3 mt-2 rounded-lg bg-signal-tint px-3 py-2 text-sm">{notice}</p>}

      {rec.recording ? (
        <div className="flex items-center gap-3 p-3">
          <button type="button" onClick={rec.cancel} aria-label={t("discard")} className="btn-icon text-danger"><Trash2 size={20} /></button>
          <span className="flex flex-1 items-center gap-2.5 rounded-full bg-canvas px-4 py-2.5">
            <span className="h-2.5 w-2.5 animate-pulse rounded-full bg-danger" />
            <span className="tabular text-sm font-semibold">{clockOf(rec.seconds)}</span>
            <span className="flex h-6 flex-1 items-center gap-[2px] overflow-hidden" aria-hidden>
              {rec.levels.map((l, i) => <span key={i} className="w-[3px] shrink-0 rounded-full bg-cobalt" style={{ height: `${Math.max(12, l * 100)}%` }} />)}
            </span>
          </span>
          <button type="button" onClick={() => void finishVoice()} aria-label={t("sendVoice")}
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-cobalt text-on-cobalt active:scale-90">
            <SendHorizontal size={19} className="rtl:-scale-x-100" />
          </button>
        </div>
      ) : (
        <form onSubmit={submit} className="flex items-end gap-2 p-3">
          <div className="relative" ref={menuRef}>
            <button type="button" onClick={() => setMenu((m) => !m)} aria-label={t("attach")} aria-expanded={menu}
                    className={`btn-icon h-11 w-11 transition-transform ${menu ? "rotate-45 text-cobalt" : ""}`}>
              {menu ? <X size={21} /> : <Paperclip size={21} />}
            </button>
            {menuP.mounted && (
              <div role="menu" data-state={menuP.state}
                   className="motion-pop absolute bottom-14 start-0 z-30 w-56 rounded-[var(--radius-card)] bg-raised p-1.5 shadow-[var(--shadow-float)] ring-1 ring-line">
                <button role="menuitem" type="button" className={item} onClick={() => { setMenu(false); photoInput.current?.click(); }}>
                  <span className="flex h-8 w-8 items-center justify-center rounded-full bg-signal-tint text-ink"><ImageIcon size={17} /></span> {t("attachPhotos")}
                </button>
                <button role="menuitem" type="button" className={item} onClick={() => { setMenu(false); docInput.current?.click(); }}>
                  <span className="flex h-8 w-8 items-center justify-center rounded-full bg-cobalt-tint text-cobalt"><FileText size={17} /></span> {t("attachDocument")}
                </button>
                <button role="menuitem" type="button" className={item} onClick={shareLocation}>
                  <span className="flex h-8 w-8 items-center justify-center rounded-full bg-danger/10 text-danger"><MapPin size={17} /></span> {t("attachLocation")}
                </button>
              </div>
            )}
            <input ref={photoInput} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" multiple hidden
                   onChange={(e) => { pickFiles("image", e.target.files); e.target.value = ""; }} />
            <input ref={docInput} type="file" accept={DOC_ACCEPT} multiple hidden
                   onChange={(e) => { pickFiles("document", e.target.files); e.target.value = ""; }} />
          </div>
          <label className="sr-only" htmlFor={`compose-${conversationId}`}>{t("placeholder")}</label>
          <textarea id={`compose-${conversationId}`} ref={area} rows={1} value={text} maxLength={4000} dir="auto"
                    onChange={(e) => { setText(e.target.value); if (e.target.value) sendTyping(conversationId); }} onKeyDown={onKey}
                    placeholder={t("placeholder")}
                    className="max-h-40 min-h-11 flex-1 resize-none rounded-[22px] border border-line-strong bg-canvas px-4 py-2.5 text-[15px] leading-relaxed outline-none transition focus:border-cobalt focus:bg-surface focus:ring-4 focus:ring-cobalt/12" />
          {hasText || !rec.supported ? (
            <button type="submit" aria-label={t("send")} disabled={!hasText}
                    className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full transition-[background-color,transform,opacity] duration-[var(--d-base)] ease-[var(--ease-spring)] ${
                      hasText ? "scale-100 bg-cobalt text-on-cobalt active:scale-90" : "scale-90 bg-line text-ink-faint"}`}>
              <SendHorizontal size={19} className="rtl:-scale-x-100" />
            </button>
          ) : (
            <button type="button" aria-label={t("recordVoice")} onClick={() => void rec.start().catch(() => setNotice(t("noMic")))}
                    className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-cobalt text-on-cobalt transition-transform active:scale-90">
              <Mic size={19} />
            </button>
          )}
        </form>
      )}
    </div>
  );
}

/** Voice recording with a live level meter. Picks the format the browser can record (webm/opus, or mp4 on Safari). */
function useRecorder() {
  const [recording, setRecording] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [levels, setLevels] = useState<number[]>([]);
  const [supported, setSupported] = useState(false);
  const media = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const started = useRef(0);
  const stream = useRef<MediaStream | null>(null);
  const raf = useRef(0);
  const audioCtx = useRef<AudioContext | null>(null);
  const resolver = useRef<((b: { blob: Blob; mime: string; durationMs: number } | null) => void) | null>(null);

  useEffect(() => {
    setSupported(typeof window !== "undefined" && "MediaRecorder" in window && Boolean(navigator.mediaDevices?.getUserMedia));
    return () => cleanup();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function cleanup() {
    cancelAnimationFrame(raf.current);
    void audioCtx.current?.close().catch(() => undefined);
    audioCtx.current = null;
    stream.current?.getTracks().forEach((tr) => tr.stop());
    stream.current = null;
    setRecording(false);
    setLevels([]);
    setSeconds(0);
  }

  async function start() {
    const s = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    stream.current = s;
    const mime = ["audio/webm;codecs=opus", "audio/webm", "audio/mp4", "audio/ogg;codecs=opus"].find((m) => MediaRecorder.isTypeSupported(m)) ?? "";
    const r = new MediaRecorder(s, mime ? { mimeType: mime } : undefined);
    chunks.current = [];
    r.ondataavailable = (e) => e.data.size && chunks.current.push(e.data);
    r.onstop = () => {
      const type = (r.mimeType || mime || "audio/webm").split(";")[0] ?? "audio/webm";
      const out = { blob: new Blob(chunks.current, { type }), mime: type, durationMs: Date.now() - started.current };
      resolver.current?.(out);
      resolver.current = null;
      cleanup();
    };
    media.current = r;
    started.current = Date.now();
    r.start(250);
    setRecording(true);
    // Level meter from the microphone signal.
    const ctx = new AudioContext();
    audioCtx.current = ctx;
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 256;
    ctx.createMediaStreamSource(s).connect(analyser);
    const buf = new Uint8Array(analyser.frequencyBinCount);
    let last = 0;
    const tick = (now: number) => {
      if (now - last > 90) {
        analyser.getByteTimeDomainData(buf);
        let peak = 0;
        for (const v of buf) peak = Math.max(peak, Math.abs(v - 128) / 128);
        setLevels((l) => [...l.slice(-60), Math.min(1, peak * 1.8)]);
        setSeconds((Date.now() - started.current) / 1000);
        last = now;
      }
      raf.current = requestAnimationFrame(tick);
    };
    raf.current = requestAnimationFrame(tick);
  }

  function stop(): Promise<{ blob: Blob; mime: string; durationMs: number } | null> {
    return new Promise((resolve) => {
      if (!media.current || media.current.state === "inactive") return resolve(null);
      resolver.current = resolve;
      media.current.stop();
    });
  }

  function cancel() {
    resolver.current = null;
    if (media.current && media.current.state !== "inactive") {
      media.current.onstop = () => cleanup();
      media.current.stop();
    } else cleanup();
  }

  return { recording, seconds, levels, supported, start, stop, cancel };
}
