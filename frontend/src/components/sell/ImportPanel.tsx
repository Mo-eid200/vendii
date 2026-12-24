"use client";

import {
  ArrowRight, Check, ChevronDown, ClipboardPaste, FileText, Globe, ImageOff, Info, Link2, Loader2, MapPin,
  ShieldCheck, Sparkles, Star, Tag, TriangleAlert, X,
} from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { ImportField, ImportPreview } from "@/lib/types";

export interface ImportChoice {
  preview: ImportPreview;
  useSuggestedTitle: boolean;
  /** photos to copy, cover first */
  images: string[];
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
export function ImportPanel({ onUse, onCancel, variant = "page" }: {
  onUse(c: ImportChoice): void; onCancel(): void; variant?: "page" | "sheet";
}) {
  const t = useTranslations("import");
  const locale = useLocale();
  const [mode, setMode] = useState<"link" | "text">("link");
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
  const host = hostOf(url);
  const timer = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => () => { if (timer.current) clearInterval(timer.current); }, []);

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
    setStage(0);
    timer.current = setInterval(() => setStage((s) => Math.min(s + 1, STAGES.length - 1)), 900);
    try {
      const p = await api<ImportPreview>("/v1/listings/import/preview", {
        method: "POST", body: mode === "link" ? { url: url.trim(), attested } : { text },
      });
      setPreview(p);
      setOrder(p.images.slice(0, 20));
      setBroken(new Set());
      setSuggested(!p.title || p.title.length < 15);
    } catch (err) {
      setError(err instanceof ApiError ? (t.has(`errors.${err.problem.code}`) ? t(`errors.${err.problem.code}`) : err.problem.title) : t("errors.generic"));
    } finally {
      if (timer.current) clearInterval(timer.current);
      setBusy(false);
    }
  }

  if (preview) {
    return <Preview preview={preview} order={order} setOrder={setOrder} broken={broken} setBroken={setBroken}
                    suggested={suggested} setSuggested={setSuggested} locale={locale} variant={variant}
                    onBack={() => setPreview(null)}
                    onUse={() => onUse({ preview, useSuggestedTitle: suggested, images: order.filter((u) => !broken.has(u)) })} />;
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

      <div className="grid grid-cols-2 gap-1 rounded-[var(--radius-control)] bg-canvas p-1 text-sm font-semibold" role="tablist">
        {(["link", "text"] as const).map((m) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                  className={`flex h-10 items-center justify-center gap-2 rounded-[11px] transition ${mode === m ? "bg-surface shadow" : "text-ink-soft"}`}>
            {m === "link" ? <Link2 size={16} /> : <FileText size={16} />} {t(m === "link" ? "byLink" : "byText")}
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
            {host ? (
              <span className="badge-trust"><Globe size={14} /> {t("siteDetected", { site: host })}</span>
            ) : (
              <>
                <span className="text-ink-soft">{t("worksWith")}</span>
                {["merrjep.al", "merrjep.com", t("anySite")].map((s) => <span key={s} className="badge-quiet">{s}</span>)}
              </>
            )}
          </div>
          <label className={`flex cursor-pointer items-start gap-3 rounded-[var(--radius-control)] border p-3.5 text-sm transition ${attested ? "border-trust bg-trust-tint/60" : "border-line-strong"}`}>
            <input type="checkbox" required checked={attested} onChange={(e) => setAttested(e.target.checked)} className="mt-0.5 h-4 w-4 accent-[var(--color-trust)]" />
            <span><span className="flex items-center gap-1.5 font-semibold"><ShieldCheck size={16} className="text-trust" /> {t("attestTitle")}</span>
              <span className="mt-0.5 block text-ink-soft">{t("attest")}</span></span>
          </label>
        </>
      ) : (
        <textarea className="field" rows={8} required minLength={20} maxLength={20000} value={text} onChange={(e) => setText(e.target.value)}
                  placeholder={t("pastePlaceholder")} dir="auto" />
      )}
      {error && <p className="flex items-start gap-2 rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert"><TriangleAlert size={16} className="mt-0.5 shrink-0" /> {error}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary h-12 px-6" disabled={busy || (mode === "link" && (!host || !attested))}>
          <Sparkles size={18} /> {t("read")}
        </button>
        <button type="button" className="btn-ghost h-12" onClick={onCancel}>{variant === "sheet" ? t("cancel") : t("scratch")}</button>
      </div>
      <p className="text-xs text-ink-soft">{t("policy")}</p>
    </form>
  );
}

function Preview({ preview: p, order, setOrder, broken, setBroken, suggested, setSuggested, locale, variant, onBack, onUse }: {
  preview: ImportPreview; order: string[]; setOrder(v: string[]): void; broken: Set<string>; setBroken(v: Set<string>): void;
  suggested: boolean; setSuggested(v: boolean): void; locale: string; variant: "page" | "sheet"; onBack(): void; onUse(): void;
}) {
  const t = useTranslations("import");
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
        <button type="button" className="btn-primary h-12 px-6" onClick={onUse}><Sparkles size={18} /> {t("use")}</button>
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
