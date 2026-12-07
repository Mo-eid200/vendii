"use client";

import { ImagePlus, Loader2, Plus, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { AdminField } from "@/lib/admin";
import { pick } from "@/lib/format";
import { uploadImage } from "@/lib/media";
import { RefLabel } from "./Cell";

type Props = { field: AdminField; value: unknown; onChange(v: unknown): void; disabled?: boolean; locale: string; error?: string };

const LANGS = ["sq", "en", "ar", "it"];

export function FieldInput(p: Props) {
  const id = useId();
  const t = useTranslations("admin");
  const { field, value, onChange, disabled, locale, error } = p;
  const label = pick(field.label, locale);
  const cls = `field ${error ? "border-danger" : ""}`;
  const head = (
    <label htmlFor={id} className="label">
      {label}{field.required && !disabled && <span className="text-danger"> *</span>}
      {disabled && <span className="ms-2 text-xs font-normal text-ink-faint">{t("readOnly")}</span>}
    </label>
  );
  const foot = (
    <>
      {field.help && <p className="mt-1 text-xs text-ink-faint">{pick(field.help, locale)}</p>}
      {error && <p className="mt-1 text-sm text-danger" role="alert">{error}</p>}
    </>
  );
  const str = value === null || value === undefined ? "" : String(value);

  switch (field.kind) {
    case "bool":
      return (
        <div>
          <label className="flex h-11 items-center justify-between gap-3 rounded-xl border border-line bg-card px-3.5">
            <span className="text-sm font-medium">{label}</span>
            <input id={id} type="checkbox" disabled={disabled} className="h-5 w-5 accent-[var(--color-brand)]"
                   checked={value === true} onChange={(e) => onChange(e.target.checked)} />
          </label>
          {foot}
        </div>
      );
    case "enum":
      return (
        <div>{head}
          <select id={id} className={cls} disabled={disabled} value={str} onChange={(e) => onChange(e.target.value || null)}>
            <option value="">{t("none")}</option>
            {field.options.map((o) => <option key={o} value={o}>{o}</option>)}
          </select>{foot}
        </div>
      );
    case "textarea":
      return <div>{head}<textarea id={id} className={`${cls} h-32 py-2.5`} disabled={disabled} value={str} maxLength={field.max_length ?? undefined}
                                  onChange={(e) => onChange(e.target.value)} />{foot}</div>;
    case "int":
    case "number":
      return <div>{head}<input id={id} className={cls} type="number" inputMode="decimal" disabled={disabled} dir="ltr"
                               step={field.kind === "int" ? 1 : "any"} min={field.min ?? undefined} max={field.max ?? undefined}
                               value={str} onChange={(e) => onChange(e.target.value === "" ? null : e.target.value)} />{foot}</div>;
    case "money":
      return (
        <div>{head}
          <input id={id} className={cls} type="number" inputMode="decimal" step="0.01" min={0} disabled={disabled} dir="ltr"
                 value={value === null || value === undefined ? "" : Number(value) / 100}
                 onChange={(e) => onChange(e.target.value === "" ? null : Math.round(Number(e.target.value) * 100))} />
          <p className="mt-1 text-xs text-ink-faint">{t("minorHint", { currency: "EUR/ALL" })}</p>{foot}
        </div>
      );
    case "date":
      return <div>{head}<input id={id} className={cls} type="date" disabled={disabled} value={str.slice(0, 10)}
                               onChange={(e) => onChange(e.target.value || null)} />{foot}</div>;
    case "datetime":
      return <div>{head}<input id={id} className={cls} type="datetime-local" disabled={disabled}
                               value={str ? toLocalInput(str) : ""}
                               onChange={(e) => onChange(e.target.value ? new Date(e.target.value).toISOString() : null)} />{foot}</div>;
    case "i18n":
      return <div>{head}<I18nInput value={(value as Record<string, string>) ?? {}} onChange={onChange} disabled={disabled} />{foot}</div>;
    case "json":
      return <div>{head}<JsonInput value={value} onChange={onChange} disabled={disabled} />{foot}</div>;
    case "tags":
      return <div>{head}<TagsInput value={(value as string[]) ?? []} options={field.options} onChange={onChange} disabled={disabled} />{foot}</div>;
    case "ref":
      return <div>{head}<RefPicker resource={field.ref!} value={str || null} onChange={onChange} disabled={disabled} />{foot}</div>;
    case "refs":
      return <div>{head}<RefMulti resource={field.ref!} value={(value as string[]) ?? []} onChange={onChange} disabled={disabled} />{foot}</div>;
    case "point": {
      const pt = (value as { lat: number; lng: number } | null) ?? null;
      const set = (k: "lat" | "lng", v: string) => {
        const next = { lat: pt?.lat ?? 0, lng: pt?.lng ?? 0, [k]: Number(v) };
        onChange(v === "" && !pt ? null : next);
      };
      return (
        <div>{head}
          <div className="grid grid-cols-2 gap-2" dir="ltr">
            <input className={cls} type="number" step="any" placeholder={t("lat")} disabled={disabled} value={pt?.lat ?? ""} onChange={(e) => set("lat", e.target.value)} />
            <input className={cls} type="number" step="any" placeholder={t("lng")} disabled={disabled} value={pt?.lng ?? ""} onChange={(e) => set("lng", e.target.value)} />
          </div>{foot}
        </div>
      );
    }
    case "image":
      return <div>{head}<ImageUrlInput id={id} value={str} disabled={disabled} onChange={onChange} className={cls} />{foot}</div>;
    case "range":
      return <div>{head}<input id={id} className={cls} dir="ltr" disabled={disabled} placeholder={t("rangeHint")} value={str}
                               onChange={(e) => onChange(e.target.value)} />{foot}</div>;
    default:
      return <div>{head}<input id={id} className={cls} disabled={disabled} value={str} maxLength={field.max_length ?? undefined}
                               dir={field.kind === "ltree" || field.kind === "uuid" || field.kind === "char" ? "ltr" : undefined}
                               onChange={(e) => onChange(e.target.value)} />{foot}</div>;
  }
}

function toLocalInput(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function I18nInput({ value, onChange, disabled }: { value: Record<string, string>; onChange(v: unknown): void; disabled?: boolean }) {
  const t = useTranslations("admin");
  const [extra, setExtra] = useState("");
  const langs = useMemo(() => [...new Set([...LANGS, ...Object.keys(value)])], [value]);
  return (
    <div className="space-y-1.5 rounded-xl border border-line bg-ink/[0.015] p-2">
      {langs.map((l) => (
        <div key={l} className="flex items-center gap-2">
          <span className="w-8 shrink-0 text-center text-xs font-bold uppercase text-ink-faint">{l}</span>
          <input className="field h-9" dir={l === "ar" ? "rtl" : "ltr"} disabled={disabled} value={value[l] ?? ""}
                 aria-label={`${t("language")} ${l}`} onChange={(e) => onChange({ ...value, [l]: e.target.value })} />
        </div>
      ))}
      {!disabled && (
        <div className="flex items-center gap-2 pt-1">
          <input className="field h-8 w-24 text-sm" placeholder="de, tr…" value={extra} onChange={(e) => setExtra(e.target.value.toLowerCase())} dir="ltr" />
          <button type="button" className="btn-ghost h-8 px-3 text-sm" disabled={!/^[a-z]{2,3}$/.test(extra)}
                  onClick={() => { onChange({ ...value, [extra]: value[extra] ?? "" }); setExtra(""); }}>
            <Plus size={14} /> {t("addLanguage")}
          </button>
        </div>
      )}
    </div>
  );
}

function JsonInput({ value, onChange, disabled }: { value: unknown; onChange(v: unknown): void; disabled?: boolean }) {
  const t = useTranslations("admin");
  const [text, setText] = useState(() => (value === null || value === undefined ? "" : JSON.stringify(value, null, 2)));
  const [bad, setBad] = useState(false);
  return (
    <>
      <textarea className={`field h-40 py-2 font-mono text-xs ${bad ? "border-danger" : ""}`} dir="ltr" disabled={disabled} value={text}
                spellCheck={false}
                onChange={(e) => {
                  setText(e.target.value);
                  if (!e.target.value.trim()) { setBad(false); onChange(null); return; }
                  try { onChange(JSON.parse(e.target.value)); setBad(false); } catch { setBad(true); }
                }} />
      {bad && <p className="mt-1 text-sm text-danger">{t("invalidJson")}</p>}
    </>
  );
}

function TagsInput({ value, options, onChange, disabled }: { value: string[]; options: string[]; onChange(v: unknown): void; disabled?: boolean }) {
  const [draft, setDraft] = useState("");
  const add = (v: string) => {
    const x = v.trim();
    if (x && !value.includes(x)) onChange([...value, x]);
    setDraft("");
  };
  if (options.length) {
    return (
      <div className="flex flex-wrap gap-1.5">
        {options.map((o) => (
          <button key={o} type="button" disabled={disabled} aria-pressed={value.includes(o)}
                  className={`chip h-8 ${value.includes(o) ? "chip-on" : ""}`}
                  onClick={() => onChange(value.includes(o) ? value.filter((x) => x !== o) : [...value, o])}>{o}</button>
        ))}
      </div>
    );
  }
  return (
    <div className="flex min-h-11 flex-wrap items-center gap-1.5 rounded-xl border border-line bg-card p-1.5">
      {value.map((v) => (
        <span key={v} className="inline-flex items-center gap-1 rounded-full bg-brand-tint px-2.5 py-1 text-sm" dir="auto">
          {v}{!disabled && <button type="button" onClick={() => onChange(value.filter((x) => x !== v))} aria-label="remove"><X size={12} /></button>}
        </span>
      ))}
      {!disabled && (
        <input className="min-w-24 flex-1 bg-transparent px-1 outline-none" value={draft} onChange={(e) => setDraft(e.target.value)}
               onKeyDown={(e) => { if (e.key === "Enter" || e.key === ",") { e.preventDefault(); add(draft); } }}
               onBlur={() => draft && add(draft)} />
      )}
    </div>
  );
}

function useLookup(resource: string, q: string, open: boolean) {
  const [items, setItems] = useState<{ value: string; label: string }[]>([]);
  useEffect(() => {
    if (!open) return;
    const h = setTimeout(() => {
      api<{ value: string; label: string }[]>(`/v1/admin/r/${resource}/lookup`, { query: { q } }).then(setItems).catch(() => setItems([]));
    }, 200);
    return () => clearTimeout(h);
  }, [resource, q, open]);
  return items;
}

export function RefPicker({ resource, value, onChange, disabled }: { resource: string; value: string | null; onChange(v: unknown): void; disabled?: boolean }) {
  const t = useTranslations("admin");
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const items = useLookup(resource, q, open);
  return (
    <div className="relative">
      <div className="flex gap-1.5">
        <button type="button" disabled={disabled} onClick={() => setOpen(!open)}
                className="field flex items-center text-start disabled:opacity-70">
          {value ? <RefLabel resource={resource} id={value} /> : <span className="text-ink-faint">{t("pick")}</span>}
        </button>
        {value && !disabled && <button type="button" className="btn-ghost h-11 w-11 p-0" onClick={() => onChange(null)} aria-label="clear"><X size={16} /></button>}
      </div>
      {open && !disabled && (
        <div className="absolute inset-x-0 top-12 z-30 rounded-xl border border-line bg-card p-2 shadow-xl">
          <input autoFocus className="field h-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")}
                 onKeyDown={(e) => e.key === "Escape" && setOpen(false)} />
          <ul className="mt-1 max-h-60 overflow-auto">
            {items.map((it) => (
              <li key={it.value}>
                <button type="button" className="w-full rounded-lg px-2 py-1.5 text-start text-sm hover:bg-brand-tint"
                        onClick={() => { onChange(it.value); setOpen(false); }}>{it.label}</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function RefMulti({ resource, value, onChange, disabled }: { resource: string; value: string[]; onChange(v: unknown): void; disabled?: boolean }) {
  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap gap-1.5">
        {value.map((v) => (
          <span key={v} className="inline-flex items-center gap-1 rounded-full bg-brand-tint px-2.5 py-1 text-sm">
            <RefLabel resource={resource} id={v} />
            {!disabled && <button type="button" onClick={() => onChange(value.filter((x) => x !== v))} aria-label="remove"><X size={12} /></button>}
          </span>
        ))}
      </div>
      {!disabled && <RefPicker resource={resource} value={null} onChange={(v) => v && !value.includes(String(v)) && onChange([...value, String(v)])} />}
    </div>
  );
}

/** Banner/creative image: upload a file (stored on the CDN, URL saved) or paste an existing https:// link. */
function ImageUrlInput({ id, value, disabled, onChange, className }: {
  id: string; value: string; disabled?: boolean; onChange(v: unknown): void; className: string;
}) {
  const t = useTranslations("admin");
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  async function pickFile(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setFailed(false);
    try {
      const r = await uploadImage(file, "ad_creative", api);
      const url = r.urls.full_1600 ?? r.urls.card_640 ?? Object.values(r.urls)[0];
      if (!url) throw new Error("no variants");
      onChange(url);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      <div className="flex items-center gap-3">
        <button type="button" disabled={disabled || busy} onClick={() => input.current?.click()}
                className="relative flex h-20 w-36 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-dashed border-line-strong bg-canvas text-ink-faint hover:border-brand hover:text-brand">
          {value ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={value} alt="" className="h-full w-full object-cover" />
          ) : busy ? <Loader2 className="animate-spin" size={20} /> : <ImagePlus size={22} />}
          {busy && value && <span className="absolute inset-0 flex items-center justify-center bg-night/40 text-white"><Loader2 className="animate-spin" size={20} /></span>}
        </button>
        <div className="min-w-0 flex-1 space-y-1">
          <button type="button" className="btn-ghost h-9 px-3 text-sm" disabled={disabled || busy} onClick={() => input.current?.click()}>
            {busy ? t("uploading") : t("uploadImage")}
          </button>
          {failed && <p className="text-sm text-danger" role="alert">{t("uploadFailed")}</p>}
        </div>
        {value && !disabled && (
          <button type="button" className="btn-ghost h-9 w-9 p-0" onClick={() => onChange(null)} aria-label="clear"><X size={16} /></button>
        )}
      </div>
      <input id={id} className={className} dir="ltr" disabled={disabled} value={value} placeholder="https://"
             onChange={(e) => onChange(e.target.value)} />
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" hidden
             onChange={(e) => { void pickFile(e.target.files?.[0]); e.target.value = ""; }} />
    </div>
  );
}
