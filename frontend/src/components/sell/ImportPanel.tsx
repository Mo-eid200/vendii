"use client";

import { Check, ClipboardPaste, Link2, Loader2, TriangleAlert } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { ImportPreview } from "@/lib/types";

export interface ImportChoice {
  preview: ImportPreview;
  useSuggestedTitle: boolean;
  images: string[];
}

/**
 * Bring an ad you already published elsewhere: paste its link (we read that one page, like a link
 * preview) or paste its text. You confirm it's yours, pick the photos to keep, then fill in only
 * what we could not find.
 */
export function ImportPanel({ onUse, onCancel }: { onUse(c: ImportChoice): void; onCancel(): void }) {
  const t = useTranslations("import");
  const locale = useLocale();
  const [mode, setMode] = useState<"link" | "text">("link");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [attested, setAttested] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [suggested, setSuggested] = useState(false);

  async function read(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const p = await api<ImportPreview>("/v1/listings/import/preview", {
        method: "POST", body: mode === "link" ? { url: url.trim(), attested } : { text },
      });
      setPreview(p);
      setPicked(new Set(p.images.slice(0, 20)));
      setSuggested(!p.title || p.title.length < 15);
    } catch (err) {
      setError(err instanceof ApiError ? (t.has(`errors.${err.problem.code}`) ? t(`errors.${err.problem.code}`) : err.problem.title) : t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  if (preview) {
    const found = Object.keys(preview.attributes).length;
    return (
      <div className="space-y-6">
        <div className="flex items-start gap-3 rounded-[var(--radius-control)] bg-trust-tint p-4 text-trust">
          <Check className="mt-0.5 shrink-0" />
          <div>
            <p className="font-semibold">{t("foundTitle", { count: found + (preview.price ? 1 : 0) + (preview.title ? 1 : 0) })}</p>
            <p className="text-sm text-ink">{preview.source.site ? t("from", { site: preview.source.site }) : t("fromText")}</p>
          </div>
        </div>

        <dl className="grid gap-3 sm:grid-cols-2">
          <Item k={t("category")} v={preview.category?.name ?? t("chooseLater")} warn={!preview.category} />
          <Item k={t("price")} v={preview.price ? formatMoney({ amount: preview.price.amount_minor, currency: preview.price.currency }, locale) ?? "—" : t("addLater")} warn={!preview.price} />
          <Item k={t("location")} v={preview.location?.name ?? t("addLater")} warn={!preview.location} />
          <Item k={t("details")} v={t("fieldsFound", { count: found })} />
        </dl>

        {preview.title && preview.suggested_title && preview.suggested_title !== preview.title && (
          <fieldset className="space-y-2">
            <legend className="label">{t("titleChoice")}</legend>
            {[false, true].map((s) => (
              <label key={String(s)} className={`flex cursor-pointer gap-3 rounded-[var(--radius-control)] border p-3 ${suggested === s ? "border-cobalt bg-cobalt-tint" : "border-line"}`}>
                <input type="radio" checked={suggested === s} onChange={() => setSuggested(s)} className="mt-1 accent-[var(--color-cobalt)]" />
                <span><span className="block text-xs text-ink-soft">{s ? t("suggested") : t("yours")}</span><span dir="auto">{s ? preview.suggested_title : preview.title}</span></span>
              </label>
            ))}
          </fieldset>
        )}

        {preview.images.length > 0 && (
          <div>
            <p className="label">{t("photos", { n: picked.size, total: preview.images.length })}</p>
            <div className="grid grid-cols-3 gap-2 sm:grid-cols-5">
              {preview.images.map((src) => {
                const on = picked.has(src);
                return (
                  <button key={src} type="button" aria-pressed={on} onClick={() => setPicked((p) => { const n = new Set(p); on ? n.delete(src) : n.add(src); return n; })}
                          className={`relative aspect-square overflow-hidden rounded-xl ring-2 transition ${on ? "ring-cobalt" : "opacity-50 ring-transparent"}`}>
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={src} alt="" loading="lazy" referrerPolicy="no-referrer" className="h-full w-full object-cover" />
                    {on && <span className="absolute end-1.5 top-1.5 rounded-full bg-cobalt p-0.5 text-on-cobalt"><Check size={14} /></span>}
                  </button>
                );
              })}
            </div>
            <p className="hint">{t("photosNote")}</p>
          </div>
        )}

        {preview.missing_required.length > 0 && (
          <div className="rounded-[var(--radius-control)] bg-signal-tint p-4">
            <p className="flex items-center gap-2 font-semibold"><TriangleAlert size={18} /> {t("stillNeeded")}</p>
            <p className="mt-1 text-sm">{preview.missing_required.map((m) => m.label).join(", ")}</p>
          </div>
        )}

        <div className="flex flex-wrap gap-2">
          <button type="button" className="btn-primary" onClick={() => onUse({ preview, useSuggestedTitle: suggested, images: [...picked] })}>{t("use")}</button>
          <button type="button" className="btn-ghost" onClick={() => setPreview(null)}>{t("again")}</button>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={read} className="space-y-5">
      <div>
        <h2 className="text-xl font-bold">{t("title")}</h2>
        <p className="mt-1 text-ink-soft">{t("intro")}</p>
      </div>
      <div className="grid grid-cols-2 gap-1 rounded-[var(--radius-control)] bg-canvas p-1 text-sm font-semibold" role="tablist">
        {(["link", "text"] as const).map((m) => (
          <button key={m} type="button" role="tab" aria-selected={mode === m} onClick={() => setMode(m)}
                  className={`flex h-10 items-center justify-center gap-2 rounded-[11px] ${mode === m ? "bg-surface shadow" : "text-ink-soft"}`}>
            {m === "link" ? <Link2 size={16} /> : <ClipboardPaste size={16} />} {t(m === "link" ? "byLink" : "byText")}
          </button>
        ))}
      </div>
      {mode === "link" ? (
        <>
          <input className="field" type="url" dir="ltr" required placeholder="https://…" value={url} onChange={(e) => setUrl(e.target.value)} />
          <label className="flex cursor-pointer items-start gap-3 text-sm">
            <input type="checkbox" required checked={attested} onChange={(e) => setAttested(e.target.checked)} className="mt-1 accent-[var(--color-cobalt)]" />
            <span>{t("attest")}</span>
          </label>
        </>
      ) : (
        <textarea className="field" rows={8} required minLength={20} maxLength={20000} value={text} onChange={(e) => setText(e.target.value)}
                  placeholder={t("pastePlaceholder")} dir="auto" />
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button className="btn-primary" disabled={busy}>{busy ? <><Loader2 size={16} className="animate-spin" /> {t("reading")}</> : t("read")}</button>
        <button type="button" className="btn-ghost" onClick={onCancel}>{t("scratch")}</button>
      </div>
      <p className="text-xs text-ink-soft">{t("policy")}</p>
    </form>
  );
}

function Item({ k, v, warn = false }: { k: string; v: string; warn?: boolean }) {
  return (
    <div className="rounded-[var(--radius-control)] border border-line p-3">
      <dt className="text-sm text-ink-soft">{k}</dt>
      <dd className={`font-semibold ${warn ? "text-ink-soft" : ""}`}>{v}</dd>
    </div>
  );
}
