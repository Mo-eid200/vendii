"use client";

import {
  ArrowRight, Bookmark, Briefcase, Car, Check, ChevronDown, ClipboardPaste, Copy, FileCode2, FileText, Globe, Home, ImageOff, Info, Link2,
  Loader2, MapPin, MousePointerClick, ShieldAlert, ShieldCheck, Sparkles, Star, Tag, TriangleAlert, Upload, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import {
  bookmarkletCode, CAPTURE_IMAGES, CAPTURE_IMAGES_RESULT, CAPTURE_READY, readCapture, readClipboardCapture,
  savedPageUrl, slimPage, type Captured,
} from "@/lib/importCapture";
import { detectImportKind, type ImportKind } from "@/lib/importKind";
import type { ImportField, ImportPreview } from "@/lib/types";

export interface ImportChoice {
  preview: ImportPreview;
  useSuggestedTitle: boolean;
  /** photos to copy, cover first */
  images: string[];
  /** photos the seller's own browser already fetched (sites that refuse our server), by address */
  blobs?: Record<string, Blob>;
}

const STAGES = ["open", "photos", "details", "match"] as const;

/** "merrjep.al" from whatever the person pasted, or null while it isn't a link yet. */
function hostOf(raw: string): string | null {
  try {
    const u = new URL(raw.trim());
    return /^https?:$/.test(u.protocol) && u.hostname.includes(".") ? u.hostname.replace(/^www\./, "") : null;
  } catch {
    return null;
  }
}

/**
 * Bring an ad you already published elsewhere. Paste its link (we read that one page, like a link preview)
 * or its text; see everything we understood, each value with what the other site called it; keep the photos
 * you want; one press fills the listing form. Fields we couldn't match stay empty for you.
 *
 * `variant="sheet"` is the same flow inside the listing form (opened from "Import from a link").
 */
export function ImportPanel({ onUse, onCancel, variant = "page", capture = false }: {
  onUse(c: ImportChoice): void | Promise<void>; onCancel(): void; variant?: "page" | "sheet";
  /** opened by the VENDII button from the ad's own page: wait for the page it sends */
  capture?: boolean;
}) {
  const t = useTranslations("import");
  const locale = useLocale();
  const [mode, setMode] = useState<"link" | "text" | "file">("link");
  const [captured, setCaptured] = useState<Captured | null>(null);
  const [waiting, setWaiting] = useState(capture);        // for the VENDII button's page
  const [slow, setSlow] = useState(false);               // it didn't arrive: offer the clipboard copy
  const [blocked, setBlocked] = useState(false);         // the site refused our server
  const [fileName, setFileName] = useState<string | null>(null);
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [order, setOrder] = useState<string[]>([]);        // photos kept, cover first
  const [broken, setBroken] = useState<Set<string>>(new Set());
  const [suggested, setSuggested] = useState(false);
  // The kind of ad comes first: guessed from the link or the text, and the seller confirms or changes it.
  const [kind, setKind] = useState<ImportKind | null>(null);
  const [kindPicked, setKindPicked] = useState(false);
  const host = hostOf(url);
  const guess = useMemo(() => detectImportKind(mode === "text" ? text : url), [mode, text, url]);
  useEffect(() => { if (!kindPicked) setKind(guess); }, [guess, kindPicked]);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (timer.current) clearInterval(timer.current); }, []);

  // The VENDII button opened this page from the ad: say we're ready until the page arrives.
  useEffect(() => {
    if (!capture || typeof window === "undefined") return;
    const opener = window.opener as Window | null;
    const onMsg = (e: MessageEvent) => {
      if (!opener || e.source !== opener) return;
      const c = readCapture(e.data);
      if (!c) return;
      setCaptured(c); setUrl(c.url); setMode("link"); setWaiting(false);
    };
    window.addEventListener("message", onMsg);
    const ping = setInterval(() => opener?.postMessage({ type: CAPTURE_READY }, "*"), 400);
    opener?.postMessage({ type: CAPTURE_READY }, "*");
    const late = setTimeout(() => setSlow(true), 5000);
    return () => { window.removeEventListener("message", onMsg); clearInterval(ping); clearTimeout(late); };
  }, [capture]);
  useEffect(() => { if (captured) setWaiting(false); }, [captured]);

  async function fromClipboard() {
    try {
      const c = readClipboardCapture(await navigator.clipboard.readText());
      if (c) { setCaptured(c); setUrl(c.url); setMode("link"); setWaiting(false); setError(null); }
      else setError(t("capture.notOnClipboard"));
    } catch { setError(t("capture.clipboardDenied")); }
  }

  async function fromFile(file: File | undefined) {
    if (!file) return;
    const html = await file.text();
    const at = savedPageUrl(html);
    setFileName(file.name);
    setCaptured({ url: at ?? "", html: slimPage(html) });
    if (at) setUrl(at);
  }

  /** The photos the seller kept, fetched by their own browser through the VENDII button (if it's still open). */
  async function browserPhotos(urls: string[]): Promise<Record<string, Blob>> {
    const opener = typeof window !== "undefined" ? (window.opener as Window | null) : null;
    if (!capture || !opener || opener.closed || !captured || !urls.length) return {};
    let origin: string;
    try { origin = new URL(captured.url).origin; } catch { return {}; }
    return new Promise((resolve) => {
      const done = (out: Record<string, Blob>) => { window.removeEventListener("message", onMsg); clearTimeout(stop); resolve(out); };
      const onMsg = (e: MessageEvent) => {
        if (e.source !== opener || !e.data || e.data.type !== CAPTURE_IMAGES_RESULT || !Array.isArray(e.data.items)) return;
        const out: Record<string, Blob> = {};
        for (const it of e.data.items as { url: unknown; blob: unknown }[]) {
          if (typeof it.url === "string" && urls.includes(it.url) && it.blob instanceof Blob && it.blob.type.startsWith("image/") && it.blob.size < 15_000_000) out[it.url] = it.blob;
        }
        done(out);
      };
      const stop = setTimeout(() => done({}), 20_000);
      window.addEventListener("message", onMsg);
      opener.postMessage({ type: CAPTURE_IMAGES, urls }, origin);
    });
  }

  async function paste() {
    try {
      const v = (await navigator.clipboard.readText()).trim();
      if (!v) return;
      if (/^https?:\/\//i.test(v)) { setMode("link"); setUrl(v); } else { setMode("text"); setText(v); }
    } catch { /* the browser said no: typing still works */ }
  }

  async function read(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setBlocked(false);
    setStage(0);
    timer.current = setInterval(() => setStage((s) => Math.min(s + 1, STAGES.length - 1)), 900);
    try {
      const body = captured && (mode === "file" || (mode === "link" && captured.url === url.trim()))
        ? { url: (captured.url || url).trim(), html: captured.html, attested, sector: kind }
        : mode === "link" ? { url: url.trim(), attested, sector: kind } : { text, sector: kind };
      const p = await api<ImportPreview>("/v1/listings/import/preview", { method: "POST", body });
      setPreview(p);
      setOrder(p.images.slice(0, 20));
      setBroken(new Set());
      setSuggested(!p.title || p.title.length < 15);
    } catch (err) {
      if (err instanceof ApiError && err.problem.code === "import_site_blocked") setBlocked(true);
      else setError(err instanceof ApiError ? (t.has(`errors.${err.problem.code}`) ? t(`errors.${err.problem.code}`) : err.problem.title) : t("errors.generic"));
    } finally {
      if (timer.current) clearInterval(timer.current);
      setBusy(false);
    }
  }

  if (preview) {
    return <Preview preview={preview} order={order} setOrder={setOrder} broken={broken} setBroken={setBroken}
                    suggested={suggested} setSuggested={setSuggested} locale={locale} variant={variant}
                    onBack={() => setPreview(null)}
                    onUse={async () => {
                      const images = order.filter((u) => !broken.has(u));
                      onUse({ preview, useSuggestedTitle: suggested, images, blobs: await browserPhotos(images) });
                    }} />;
  }

  if (waiting) {
    return (
      <div className="space-y-5 text-center" aria-live="polite">
        <span className="tone-halo tone-glow mx-auto flex h-14 w-14 items-center justify-center rounded-2xl text-white"><Loader2 size={24} className="animate-spin" /></span>
        <div>
          <h2 className="text-xl font-bold">{t("capture.waitingTitle")}</h2>
          <p className="mt-1 text-ink-soft">{t("capture.waitingBody")}</p>
        </div>
        {slow && (
          <div className="mx-auto max-w-md space-y-3 rounded-[var(--radius-control)] bg-canvas p-4 text-start text-sm">
            <p>{t("capture.slow")}</p>
            <div className="flex flex-wrap gap-2">
              <button type="button" className="btn-primary h-10" onClick={() => void fromClipboard()}><ClipboardPaste size={16} /> {t("capture.paste")}</button>
              <button type="button" className="btn-ghost h-10" onClick={() => setWaiting(false)}>{t("capture.manual")}</button>
            </div>
            {error && <p className="text-danger" role="alert">{error}</p>}
          </div>
        )}
      </div>
    );
  }

  if (busy) {
    return (
      <div className="halo-frame" aria-live="polite">
        <div className="rounded-[var(--radius-card)] bg-surface p-6 sm:p-8">
          <div className="flex items-center gap-3">
            <span className="relative flex h-12 w-12 items-center justify-center rounded-2xl bg-ink text-on-ink">
              <Sparkles size={22} />
              <span className="absolute inset-0 animate-[pulse-ring_1.6s_ease-out_infinite] rounded-2xl" />
            </span>
            <div className="min-w-0">
              <p className="text-lg font-bold">{t("readingTitle")}</p>
              <p className="truncate text-sm text-ink-soft" dir="ltr">{mode === "link" ? host : t("fromText")}</p>
            </div>
          </div>
          <ol className="mt-6 space-y-3">
            {STAGES.map((s, i) => (
              <li key={s} className={`flex items-center gap-3 transition-opacity duration-300 ${i <= stage ? "opacity-100" : "opacity-40"}`}>
                <span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full ${i < stage ? "bg-trust text-on-cobalt" : i === stage ? "bg-cobalt-tint text-cobalt" : "bg-canvas text-ink-faint"}`}>
                  {i < stage ? <Check size={15} /> : i === stage ? <Loader2 size={15} className="animate-spin" /> : <span className="text-xs">{i + 1}</span>}
                </span>
                <span className={i === stage ? "font-semibold" : ""}>{t(`stages.${s}`)}</span>
              </li>
            ))}
          </ol>
          <div className="mt-6 grid grid-cols-4 gap-2" aria-hidden>
            {[0, 1, 2, 3].map((i) => <div key={i} className="skeleton aspect-square bg-[linear-gradient(90deg,var(--color-canvas),var(--color-line),var(--color-canvas))] bg-[length:200%_100%]" />)}
          </div>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={read} className="space-y-5">
      <div className="flex items-start gap-4">
        <span className="tone-halo tone-glow flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl text-white"><Sparkles size={22} /></span>
        <div className="min-w-0 flex-1">
          <h2 className="text-xl font-bold sm:text-2xl">{t("title")}</h2>
          <p className="mt-1 text-ink-soft">{t("intro")}</p>
        </div>
        {variant === "sheet" && <button type="button" onClick={onCancel} className="btn-icon -me-2 -mt-1 shrink-0" aria-label={t("close")}><X size={20} /></button>}
      </div>

      <div className="grid grid-cols-3 gap-1 rounded-[var(--radius-control)] bg-canvas p-1 text-sm font-semibold" role="tablist">
        {(["link", "text", "file"] as const).map((m) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => { setMode(m); if (!capture && m !== "file") { setCaptured(null); setFileName(null); } }}
                  className={`flex h-10 items-center justify-center gap-1.5 rounded-[11px] px-1 transition ${mode === m ? "bg-surface shadow" : "text-ink-soft"}`}>
            {m === "link" ? <Link2 size={16} /> : m === "text" ? <FileText size={16} /> : <FileCode2 size={16} />}
            <span className="truncate">{t(m === "link" ? "byLink" : m === "text" ? "byText" : "byFile")}</span>
          </button>
        ))}
      </div>

      {mode === "link" ? (
        <>
          <div className="relative">
            <span className="pointer-events-none absolute inset-y-0 start-4 flex items-center text-ink-faint">
              {host ? <Check size={18} className="text-trust" /> : <Globe size={18} />}
            </span>
            <input className="field h-14 pe-28 ps-11 text-base" type="url" dir="ltr" required autoFocus={variant === "sheet"}
                   placeholder="https://www.merrjep.al/njoftim/…" value={url} onChange={(e) => setUrl(e.target.value)} aria-label={t("linkLabel")} />
            <button type="button" onClick={() => void paste()} className="btn-outline absolute end-2 top-2 h-10 px-3 text-sm">
              <ClipboardPaste size={16} /> {t("paste")}
            </button>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-sm">
            {captured && captured.url === url ? (
              <span className="badge-trust"><MousePointerClick size={14} /> {t("capture.got", { site: host ?? "" })}</span>
            ) : host ? (
              <span className="badge-trust"><Globe size={14} /> {t("siteDetected", { site: host })}</span>
            ) : (
              <>
                <span className="text-ink-soft">{t("worksWith")}</span>
                {["merrjep.al", "merrjep.com", t("anySite")].map((s) => <span key={s} className="badge-quiet">{s}</span>)}
              </>
            )}
          </div>
          <Attest attested={attested} setAttested={setAttested} />
        </>
      ) : mode === "file" ? (
        <>
          <label className="flex cursor-pointer flex-col items-center gap-2 rounded-[var(--radius-card)] border-2 border-dashed border-line-strong p-6 text-center transition hover:border-cobalt">
            <Upload size={22} className="text-cobalt" />
            <span className="font-semibold">{fileName ?? t("file.choose")}</span>
            <span className="text-sm text-ink-soft">{t("file.how")}</span>
            <input type="file" accept=".html,.htm,text/html" className="sr-only" onChange={(e) => void fromFile(e.target.files?.[0])} />
          </label>
          {captured && !captured.url && (
            <input className="field" type="url" dir="ltr" required placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} aria-label={t("file.linkNeeded")} />
          )}
          {captured && !captured.url && <p className="hint -mt-3">{t("file.linkNeeded")}</p>}
          <Attest attested={attested} setAttested={setAttested} />
        </>
      ) : (
        <textarea className="field" rows={8} required minLength={20} maxLength={20000} value={text} onChange={(e) => setText(e.target.value)}
                  placeholder={t("pastePlaceholder")} dir="auto" />
      )}
      <fieldset>
        <legend className="mb-2 flex flex-wrap items-center gap-2 text-sm font-semibold">
          {t("kind.label")}
          {kind && !kindPicked && guess === kind && <span className="badge-quiet text-xs font-medium">{t("kind.detected")}</span>}
        </legend>
        <div className="grid grid-cols-3 gap-2">
          {(["real_estate", "vehicles", "jobs"] as const).map((k) => (
            <button key={k} type="button" aria-pressed={kind === k} onClick={() => { setKind(k); setKindPicked(true); }}
                    className={`flex h-12 items-center justify-center gap-2 rounded-[var(--radius-control)] border text-sm font-semibold transition ${kind === k ? "border-cobalt bg-cobalt-tint text-cobalt" : "border-line-strong hover:border-cobalt"}`}>
              {k === "real_estate" ? <Home size={17} aria-hidden /> : k === "vehicles" ? <Car size={17} aria-hidden /> : <Briefcase size={17} aria-hidden />}
              {t(`kind.${k}`)}
            </button>
          ))}
        </div>
        {!kind && <p className="hint mt-1.5">{t("kind.pick")}</p>}
      </fieldset>
      {blocked && <Blocked host={host} locale={locale} onFile={() => setMode("file")} onText={() => setMode("text")} />}
      {error && <p className="flex items-start gap-2 rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert"><TriangleAlert size={16} className="mt-0.5 shrink-0" /> {error}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary h-12 px-6" disabled={busy || !kind || (mode === "link" && (!host || !attested))
          || (mode === "file" && (!captured || !attested || !/^https?:\/\//.test(captured.url || url)))}>
          <Sparkles size={18} /> {t("read")}
        </button>
        <button type="button" className="btn-ghost h-12" onClick={onCancel}>{variant === "sheet" ? t("cancel") : t("scratch")}</button>
      </div>
      <p className="text-xs text-ink-soft">{t("policy")}{" "}
        {!blocked && mode === "link" && <button type="button" className="font-semibold text-cobalt underline-offset-2 hover:underline" onClick={() => setBlocked(true)}>{t("capture.ownBrowserLink")}</button>}
      </p>
    </form>
  );
}

function Attest({ attested, setAttested }: { attested: boolean; setAttested(v: boolean): void }) {
  const t = useTranslations("import");
  return (
    <label className={`flex cursor-pointer items-start gap-3 rounded-[var(--radius-control)] border p-3.5 text-sm transition ${attested ? "border-trust bg-trust-tint/60" : "border-line-strong"}`}>
      <input type="checkbox" required checked={attested} onChange={(e) => setAttested(e.target.checked)} className="mt-0.5 h-4 w-4 accent-[var(--color-trust)]" />
      <span><span className="flex items-center gap-1.5 font-semibold"><ShieldCheck size={16} className="text-trust" /> {t("attestTitle")}</span>
        <span className="mt-0.5 block text-ink-soft">{t("attest")}</span></span>
    </label>
  );
}

/** The site refused our server: read the ad in the seller's own browser instead. */
function Blocked({ host, locale, onFile, onText }: { host: string | null; locale: string; onFile(): void; onText(): void }) {
  const t = useTranslations("import");
  const [copied, setCopied] = useState(false);
  const code = typeof window !== "undefined" ? bookmarkletCode(window.location.origin, locale) : "";
  return (
    <section className="space-y-4 rounded-[var(--radius-card)] border border-signal bg-signal-tint/40 p-4 sm:p-5 [animation:rise-in_var(--d-slow)_var(--ease-out)_both]" aria-live="polite">
      <div className="flex items-start gap-3">
        <ShieldAlert size={20} className="mt-0.5 shrink-0" />
        <div>
          <p className="font-bold">{t("capture.blockedTitle", { site: host ?? t("anySite") })}</p>
          <p className="mt-0.5 text-sm text-ink-soft">{t("capture.blockedBody")}</p>
        </div>
      </div>
      <ol className="space-y-3 text-sm">
        <li className="flex items-start gap-3">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-bold text-on-ink">1</span>
          <div className="min-w-0 flex-1 space-y-2">
            <p>{t("capture.step1")}</p>
            <div className="flex flex-wrap items-center gap-2">
              {/* React refuses javascript: addresses in JSX, so the bookmarklet is set on the element itself */}
              <a ref={(el) => { if (el && code) el.setAttribute("href", code); }} onClick={(e) => e.preventDefault()} draggable
                 className="tone-halo tone-glow inline-flex h-10 cursor-grab items-center gap-2 rounded-full px-4 font-semibold text-white active:cursor-grabbing"
                 title={t("capture.dragHint")}>
                <Bookmark size={16} /> {t("capture.button")}
              </a>
              <button type="button" className="btn-outline h-10 px-3 text-sm" onClick={() => { void navigator.clipboard.writeText(code).then(() => setCopied(true)); }}>
                {copied ? <Check size={15} className="text-trust" /> : <Copy size={15} />} {copied ? t("capture.copied") : t("capture.copyCode")}
              </button>
            </div>
            <p className="text-xs text-ink-soft">{t("capture.mobileHint")}</p>
          </div>
        </li>
        <li className="flex items-start gap-3">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-bold text-on-ink">2</span>
          <p>{t("capture.step2")}</p>
        </li>
        <li className="flex items-start gap-3">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-ink text-xs font-bold text-on-ink">3</span>
          <p>{t("capture.step3")}</p>
        </li>
      </ol>
      <p className="text-sm text-ink-soft">
        {t("capture.orElse")}{" "}
        <button type="button" className="font-semibold text-cobalt" onClick={onFile}>{t("capture.orFile")}</button>{" · "}
        <button type="button" className="font-semibold text-cobalt" onClick={onText}>{t("capture.orText")}</button>
      </p>
    </section>
  );
}

function Preview({ preview: p, order, setOrder, broken, setBroken, suggested, setSuggested, locale, variant, onBack, onUse }: {
  preview: ImportPreview; order: string[]; setOrder(v: string[]): void; broken: Set<string>; setBroken(v: Set<string>): void;
  suggested: boolean; setSuggested(v: boolean): void; locale: string; variant: "page" | "sheet"; onBack(): void;
  onUse(): void | Promise<void>;
}) {
  const t = useTranslations("import");
  const [going, setGoing] = useState(false);
  const [moreSpecs, setMoreSpecs] = useState(false);
  const [fullText, setFullText] = useState(false);
  const fields: ImportField[] = useMemo(() => p.fields ?? Object.entries(p.attributes).map(([key, value]) => ({
    key, label: key, value, display: String(value), via: "page" as const, source: null })), [p]);
  const photos = p.images.filter((u) => !broken.has(u));
  const kept = order.filter((u) => !broken.has(u));
  const cover = kept[0];
  const unused = (p.specs ?? []).filter((s) => !s.used);
  const counted = fields.length + (p.price ? 1 : 0) + (p.title ? 1 : 0) + (p.location ? 1 : 0) + (p.category ? 1 : 0);
  const price = p.price ? formatMoney({ amount: p.price.amount_minor, currency: p.price.currency }, locale) : null;
  const tx = p.transaction_type && t.has(`tx.${p.transaction_type}`) ? t(`tx.${p.transaction_type}`) : null;
  const title = (suggested ? p.suggested_title : p.title) ?? p.title ?? p.suggested_title;

  function toggle(src: string) {
    setOrder(order.includes(src) ? order.filter((u) => u !== src) : [...order, src]);
  }
  function makeCover(src: string) {
    setOrder([src, ...order.filter((u) => u !== src)]);
  }

  return (
    <div className="space-y-6 [animation:rise-in_var(--d-slow)_var(--ease-out)_both]">
      <div className="flex items-start gap-3 rounded-[var(--radius-card)] bg-trust-tint p-4">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-trust text-on-cobalt [animation:badge-pop_var(--d-slow)_var(--ease-spring)_both]"><Check size={20} /></span>
        <div className="min-w-0 flex-1">
          <p className="font-bold text-ink">{t("foundTitle", { count: counted })}</p>
          <p className="flex flex-wrap items-center gap-x-2 text-sm text-ink-soft">
            <span>{p.source.site ? t("from", { site: p.source.site }) : t("fromText")}</span>
            {p.ai === "used" && <span className="inline-flex items-center gap-1 font-semibold"><Sparkles size={13} className="text-[#7b5cff]" /><span className="halo-text">{t("aiUsed")}</span></span>}
          </p>
        </div>
        {variant === "sheet" && <button type="button" onClick={onBack} className="btn-icon -me-1 shrink-0" aria-label={t("again")}><X size={18} /></button>}
      </div>

      {p.warnings.includes("wanted_ad") && <Note icon={<TriangleAlert size={16} className="mt-0.5 shrink-0" />}>{t("warn.wanted_ad")}</Note>}

      {/* the listing as it will start: photos, title, price, place */}
      <div className="overflow-hidden rounded-[var(--radius-card)] border border-line">
        <div className="grid md:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
          <div className="relative aspect-[4/3] bg-canvas">
            {cover ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img key={cover} src={cover} alt="" referrerPolicy="no-referrer" className="h-full w-full object-cover [animation:fade-in_var(--d-base)_ease_both]"
                   onError={() => setBroken(new Set([...broken, cover]))} />
            ) : (
              <div className="flex h-full flex-col items-center justify-center gap-2 text-ink-faint"><ImageOff size={28} /><span className="text-sm">{t("noPhotos")}</span></div>
            )}
            {kept.length > 0 && <span className="absolute bottom-3 start-3 rounded-full bg-night/75 px-2.5 py-1 text-xs font-semibold text-white backdrop-blur">{t("photoCount", { n: kept.length })}</span>}
          </div>
          <div className="flex flex-col gap-3 p-5">
            <div className="flex flex-wrap gap-1.5">
              {p.category ? <span className="badge bg-cobalt-tint text-cobalt-strong"><Tag size={13} /> {p.category.name}</span>
                : <span className="badge bg-signal-tint text-ink">{t("chooseLater")}</span>}
              {tx && <span className="badge-quiet">{tx}</span>}
            </div>
            <p className="text-xl font-bold leading-snug" dir="auto">{title ?? t("noTitle")}</p>
            <p className="text-2xl font-extrabold tabular-nums">
              {price ?? <span className="text-base font-semibold text-ink-soft">{t("noPrice")}</span>}
              {price && p.period && <span className="ms-1 text-base font-semibold text-ink-soft">/ {t(`per.${p.period}`)}</span>}
            </p>
            <p className="flex items-center gap-1.5 text-sm text-ink-soft"><MapPin size={15} /> {p.location?.name ?? t("noPlace")}</p>
            {p.breadcrumbs && p.breadcrumbs.length > 0 && <p className="truncate text-xs text-ink-faint" dir="auto">{p.breadcrumbs.join(" › ")}</p>}
          </div>
        </div>
      </div>

      {p.title && p.suggested_title && p.suggested_title !== p.title && (
        <fieldset className="space-y-2">
          <legend className="label">{t("titleChoice")}</legend>
          <div className="grid gap-2 sm:grid-cols-2">
            {[false, true].map((s) => (
              <label key={String(s)} className={`flex cursor-pointer gap-3 rounded-[var(--radius-control)] border p-3 transition ${suggested === s ? "border-cobalt bg-cobalt-tint" : "border-line"}`}>
                <input type="radio" checked={suggested === s} onChange={() => setSuggested(s)} className="mt-1 accent-[var(--color-cobalt)]" />
                <span className="min-w-0"><span className="block text-xs text-ink-soft">{s ? t("suggested") : t("yours")}</span><span className="block truncate" dir="auto">{s ? p.suggested_title : p.title}</span></span>
              </label>
            ))}
          </div>
        </fieldset>
      )}

      {photos.length > 0 && (
        <section>
          <div className="flex items-baseline justify-between gap-3">
            <p className="label mb-0">{t("photos", { n: kept.length, total: photos.length })}</p>
            <button type="button" className="text-sm font-semibold text-cobalt" onClick={() => setOrder(kept.length === Math.min(photos.length, 20) ? [] : photos.slice(0, 20))}>
              {kept.length === Math.min(photos.length, 20) ? t("noneAll") : t("allPhotos")}
            </button>
          </div>
          <div className="mt-2 grid grid-cols-4 gap-2 sm:grid-cols-6">
            {photos.map((src) => {
              const on = order.includes(src);
              const isCover = src === cover;
              return (
                <div key={src} className={`group relative aspect-square overflow-hidden rounded-xl ring-2 transition ${on ? (isCover ? "ring-signal" : "ring-cobalt") : "opacity-45 ring-transparent"}`}>
                  <button type="button" aria-pressed={on} onClick={() => toggle(src)} className="h-full w-full" aria-label={on ? t("leaveOut") : t("keep")}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-full w-full object-cover transition group-hover:scale-105"
                         onError={() => setBroken(new Set([...broken, src]))} />
                  </button>
                  {on && <span className="pointer-events-none absolute end-1.5 top-1.5 rounded-full bg-cobalt p-0.5 text-on-cobalt"><Check size={13} /></span>}
                  {on && (isCover
                    ? <span className="pointer-events-none absolute bottom-1.5 start-1.5 rounded-full bg-signal px-2 py-0.5 text-[11px] font-bold text-ink">{t("cover")}</span>
                    : <button type="button" onClick={() => makeCover(src)} title={t("makeCover")} aria-label={t("makeCover")}
                              className="absolute bottom-1.5 start-1.5 rounded-full bg-night/70 p-1 text-white opacity-0 transition group-hover:opacity-100 focus:opacity-100"><Star size={12} /></button>)}
                </div>
              );
            })}
          </div>
          <p className="hint">{t("photosNote")}</p>
        </section>
      )}

      {fields.length > 0 && (
        <section>
          <div className="flex items-center justify-between gap-3">
            <p className="label mb-0">{t("matched", { n: fields.length })}</p>
            <div className="hidden items-center gap-3 text-xs text-ink-soft sm:flex">
              <Legend via="page" /> <Legend via="text" /> {p.ai === "used" && <Legend via="ai" />}
            </div>
          </div>
          <ul className="mt-2 divide-y divide-line overflow-hidden rounded-[var(--radius-control)] border border-line">
            {fields.map((f, i) => (
              <li key={f.key} className="flex items-start gap-3 px-4 py-3 [animation:rise_var(--d-base)_var(--ease-out)_both]" style={{ animationDelay: `${Math.min(i, 14) * 35}ms` }}>
                <Dot via={f.via} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                    <span className="text-sm text-ink-soft">{f.label}</span>
                    <span className="font-semibold" dir="auto">{f.display}</span>
                  </div>
                  {f.source && (
                    <p className="mt-0.5 flex items-center gap-1 truncate text-xs text-ink-faint" dir="auto">
                      {f.via === "ai" ? <Sparkles size={11} className="shrink-0 text-[#7b5cff]" /> : <ArrowRight size={11} className="shrink-0 rtl:rotate-180" />}
                      {f.source.label ? <span>{t("sourceSaid", { label: f.source.label, value: f.source.value })}</span> : <span>“{f.source.value}”</span>}
                    </p>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {(p.missing_required.length > 0 || p.missing_recommended.length > 0) && (
        <section className="rounded-[var(--radius-control)] bg-signal-tint/70 p-4">
          <p className="flex items-center gap-2 font-semibold"><Info size={17} /> {t("stillNeeded")}</p>
          <p className="mt-0.5 text-sm text-ink-soft">{t("stillNeededBody")}</p>
          <div className="mt-2.5 flex flex-wrap gap-1.5">
            {p.missing_required.map((m) => <span key={m.key} className="badge bg-surface text-ink ring-1 ring-signal">{m.label} *</span>)}
            {p.missing_recommended.map((m) => <span key={m.key} className="badge bg-surface/70 text-ink-soft">{m.label}</span>)}
          </div>
        </section>
      )}

      {p.description && (
        <section>
          <p className="label">{t("description")}</p>
          <p className={`whitespace-pre-line rounded-[var(--radius-control)] bg-canvas p-4 text-sm leading-relaxed ${fullText ? "" : "line-clamp-4"}`} dir="auto">{p.description}</p>
          {p.description.length > 240 && <button type="button" className="mt-1 text-sm font-semibold text-cobalt" onClick={() => setFullText(!fullText)}>{fullText ? t("less") : t("more")}</button>}
          {p.warnings.includes("contacts_removed") && <p className="hint flex items-center gap-1.5"><ShieldCheck size={14} className="text-trust" /> {t("warn.contacts_removed")}</p>}
        </section>
      )}

      {unused.length > 0 && (
        <section>
          <button type="button" onClick={() => setMoreSpecs(!moreSpecs)} className="flex items-center gap-1.5 text-sm font-semibold text-ink-soft" aria-expanded={moreSpecs}>
            <ChevronDown size={16} className={`transition ${moreSpecs ? "rotate-180" : ""}`} /> {t("unused", { n: unused.length })}
          </button>
          {moreSpecs && (
            <dl className="mt-2 grid gap-x-6 gap-y-1 text-sm sm:grid-cols-2">
              {unused.map((s, i) => <div key={i} className="flex justify-between gap-3 border-b border-line py-1.5"><dt className="text-ink-soft" dir="auto">{s.label}</dt><dd className="text-end" dir="auto">{s.value}</dd></div>)}
            </dl>
          )}
        </section>
      )}

      <div className={`flex flex-wrap items-center gap-2 border-t border-line pt-4 ${variant === "sheet" ? "sticky bottom-0 -mx-6 bg-surface px-6 pb-1 sm:-mx-8 sm:px-8" : ""}`}>
        <button type="button" className="btn-primary h-12 px-6" disabled={going}
                onClick={() => { setGoing(true); void Promise.resolve(onUse()).finally(() => setGoing(false)); }}>
          {going ? <Loader2 size={18} className="animate-spin" /> : <Sparkles size={18} />} {going ? t("using") : t("use")}
        </button>
        <button type="button" className="btn-ghost h-12" onClick={onBack}>{t("again")}</button>
        <span className="ms-auto text-xs text-ink-soft">{t("draftOnly")}</span>
      </div>
    </div>
  );
}

const VIA_STYLE: Record<ImportField["via"], string> = { page: "bg-trust", text: "bg-cobalt", ai: "bg-[linear-gradient(135deg,#7b5cff,#2f6feb,#19c2b0)]" };

function Dot({ via }: { via: ImportField["via"] }) {
  return <span className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${VIA_STYLE[via]}`} aria-hidden />;
}

function Legend({ via }: { via: ImportField["via"] }) {
  const t = useTranslations("import");
  return <span className="inline-flex items-center gap-1.5"><span className={`h-2 w-2 rounded-full ${VIA_STYLE[via]}`} />{t(`via.${via}`)}</span>;
}

function Note({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return <p className="flex items-start gap-2 rounded-[var(--radius-control)] bg-danger-tint p-3 text-sm text-danger">{icon}<span>{children}</span></p>;
}
