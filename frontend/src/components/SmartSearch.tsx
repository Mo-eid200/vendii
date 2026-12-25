"use client";

import { Loader2, Mic, Search, Square, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";

interface Parsed {
  params: Record<string, string>;
  confidence: number;
  transcript?: string;
}

type Phase = "idle" | "listening" | "recording" | "thinking";

// Minimal typing for the Web Speech API (not in lib.dom for every TS version).
interface SpeechRecognitionLike {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  maxAlternatives: number;
  onresult: ((e: { resultIndex: number; results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void;
  stop(): void;
  abort(): void;
}
type SRConstructor = new () => SpeechRecognitionLike;

const SPEECH_LANG: Record<string, string> = { sq: "sq-AL", en: "en-GB", it: "it-IT", ar: "ar-EG" };

function speechRecognition(): SRConstructor | null {
  if (typeof window === "undefined") return null;
  const w = window as unknown as { SpeechRecognition?: SRConstructor; webkitSpeechRecognition?: SRConstructor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/**
 * Search by typing or by voice. "عاوز شقة 3 غرف في بلوكو من 400 لـ 700 يورو" becomes editable filters.
 * Voice runs in the browser when it can (nothing is uploaded); otherwise a short recording goes to
 * the server once for transcription.
 */
export function SmartSearch({ initial = "", size = "lg", examples = [] }: {
  initial?: string; size?: "lg" | "md"; examples?: string[];
}) {
  const t = useTranslations("voice");
  const locale = useLocale();
  const router = useRouter();
  const [text, setText] = useState(initial);
  const [phase, setPhase] = useState<Phase>("idle");
  const [note, setNote] = useState<string | null>(null);
  const [canVoice, setCanVoice] = useState(false);
  const rec = useRef<SpeechRecognitionLike | null>(null);
  const media = useRef<MediaRecorder | null>(null);
  const finalText = useRef("");

  useEffect(() => {
    setCanVoice(Boolean(speechRecognition()) || (typeof MediaRecorder !== "undefined" && !!navigator.mediaDevices));
    return () => {
      rec.current?.abort();
      media.current?.state === "recording" && media.current.stop();
    };
  }, []);

  async function go(q: string, preParsed?: Parsed) {
    q = q.trim();
    if (!q) return router.push("/search");
    setPhase("thinking");
    try {
      const parsed = preParsed ?? (await api<Parsed>("/v1/search/parse", { method: "POST", body: { text: q } }));
      const params = parsed.confidence >= 0.25 ? parsed.params : { q };
      router.push({ pathname: "/search", query: { ...params, said: q } });
    } catch {
      router.push({ pathname: "/search", query: { q } });
    } finally {
      setPhase("idle");
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault();
    void go(text);
  }

  function listen() {
    setNote(null);
    const SR = speechRecognition();
    if (!SR) return void record();
    const r = new SR();
    r.lang = locale === "ar" && navigator.language.startsWith("ar-") ? navigator.language : SPEECH_LANG[locale] ?? locale;
    r.interimResults = true;
    r.continuous = false;
    r.maxAlternatives = 1;
    finalText.current = "";
    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i]!;
        if (res.isFinal) finalText.current += res[0].transcript;
        else interim += res[0].transcript;
      }
      setText((finalText.current + interim).trim());
    };
    r.onerror = (e) => {
      setPhase("idle");
      if (e.error === "not-allowed" || e.error === "service-not-allowed") setNote(t("micBlocked"));
      else if (e.error === "no-speech") setNote(t("noSpeech"));
      else if (e.error === "language-not-supported" || e.error === "network") void record();
    };
    r.onend = () => {
      rec.current = null;
      const said = finalText.current.trim();
      if (said) void go(said);
      else setPhase((p) => (p === "listening" ? "idle" : p));
    };
    rec.current = r;
    setPhase("listening");
    r.start();
  }

  async function record() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
      const type = ["audio/webm;codecs=opus", "audio/ogg;codecs=opus", "audio/mp4"].find((m) => MediaRecorder.isTypeSupported(m));
      const mr = new MediaRecorder(stream, type ? { mimeType: type } : undefined);
      const chunks: Blob[] = [];
      mr.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      mr.onstop = async () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const blob = new Blob(chunks, { type: mr.mimeType || "audio/webm" });
        const form = new FormData();
        form.append("audio", blob, "query.webm");
        form.append("lang", locale);
        setPhase("thinking");
        try {
          const res = await api<Parsed>("/v1/search/voice", { method: "POST", form });
          setText(res.transcript ?? "");
          await go(res.transcript ?? "", res);
        } catch (e) {
          setPhase("idle");
          setNote(e instanceof ApiError && e.status === 501 ? t("typeInstead") : t("notUnderstood"));
        }
      };
      media.current = mr;
      setPhase("recording");
      mr.start();
      setTimeout(() => mr.state === "recording" && mr.stop(), 12_000);
    } catch {
      setPhase("idle");
      setNote(t("micBlocked"));
    }
  }

  function stop() {
    rec.current?.stop();
    if (media.current?.state === "recording") media.current.stop();
  }

  const big = size === "lg";
  const live = phase === "listening" || phase === "recording";
  return (
    <div>
      <form onSubmit={submit} role="search"
            className={`flex items-center gap-2 rounded-[22px] border bg-surface transition-shadow ${live ? "border-cobalt shadow-[0_0_0_6px_rgb(39_71_214/0.12)]" : "border-line-strong shadow-[var(--shadow-card)] focus-within:border-cobalt focus-within:shadow-[0_0_0_4px_color-mix(in_oklab,var(--cobalt)_18%,transparent)]"} ${big ? "p-2 ps-5" : "p-1.5 ps-4"}`}>
        <Search size={big ? 22 : 18} className="shrink-0 text-ink-faint" aria-hidden />
        <input
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder={live ? t("listening") : t("placeholder")}
          aria-label={t("placeholder")}
          dir="auto"
          enterKeyHint="search"
          className={`min-w-0 flex-1 bg-transparent outline-none placeholder:text-ink-faint ${big ? "h-14 text-lg" : "h-10"}`}
        />
        {text && !live && (
          <button type="button" onClick={() => setText("")} className="btn-icon h-9 w-9 text-ink-soft" aria-label={t("clear")}>
            <X size={16} />
          </button>
        )}
        {canVoice && (
          <button
            type="button"
            onClick={live ? stop : listen}
            aria-pressed={live}
            aria-label={live ? t("stop") : t("speak")}
            className={`inline-flex shrink-0 items-center justify-center rounded-full transition-colors ${big ? "h-12 w-12" : "h-10 w-10"} ${live ? "animate-pulse-ring bg-cobalt text-on-cobalt" : "bg-cobalt-tint text-cobalt hover:bg-cobalt hover:text-on-cobalt"}`}
          >
            {live ? <Square size={16} fill="currentColor" /> : <Mic size={big ? 22 : 18} />}
          </button>
        )}
        <button type="submit" disabled={phase === "thinking"} className={`btn-primary rounded-[16px] ${big ? "h-12 px-6" : "h-10 px-4"}`}>
          {phase === "thinking" ? <Loader2 size={18} className="animate-spin" /> : <span>{t("search")}</span>}
        </button>
      </form>
      <p className="sr-only" aria-live="polite">{live ? t("listening") : ""}</p>
      {note && <p className="mt-2 text-sm text-danger" role="status">{note}</p>}
      {examples.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
          <span className="text-ink-soft">{t("try")}</span>
          {examples.map((ex) => (
            <button key={ex} type="button" onClick={() => { setText(ex); void go(ex); }}
                    className="rounded-full bg-surface/70 px-3 py-1.5 text-ink ring-1 ring-line-strong transition-colors hover:ring-ink-faint" dir="auto">
              {ex}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
