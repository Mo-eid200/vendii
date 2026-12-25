"use client";

import { ImagePlus, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type ReactNode } from "react";
import { api } from "@/lib/api";
import { mediaUrl, uploadMedia } from "@/lib/media";

export const ORG_KINDS = ["business", "real_estate_agency", "dealership", "car_rental", "hospitality", "developer", "property_manager", "service_provider", "other"] as const;
export const EMPLOYEES = ["1", "2-10", "11-50", "51-200", "201-1000", "1000+"] as const;

export interface BusinessFields {
  kind: (typeof ORG_KINDS)[number];
  legal_name: string;
  trade_name: string;
  registration_number: string;
  vat_number: string;
  website: string;
  phone: string;
  address: string;
  industry: string;
  employees_range: string;
  /** Uploaded logo (new businesses must add one) and what to show while editing. */
  logo_media_id: string;
  logo_preview: string;
}

export const EMPTY_BUSINESS: BusinessFields = {
  kind: "business", legal_name: "", trade_name: "", registration_number: "", vat_number: "", website: "",
  phone: "", address: "", industry: "", employees_range: "", logo_media_id: "", logo_preview: "",
};

/** Body for POST /v1/businesses or PATCH /v1/business: empty strings become null. */
export function businessBody(f: BusinessFields): Record<string, unknown> {
  const n = (v: string) => (v.trim() ? v.trim() : null);
  return {
    kind: f.kind, legal_name: f.legal_name.trim(), trade_name: n(f.trade_name), registration_number: n(f.registration_number),
    vat_number: n(f.vat_number), website: n(f.website), phone: n(f.phone), address: n(f.address), industry: n(f.industry),
    employees_range: f.employees_range || null,
    ...(f.logo_media_id ? { logo_media_id: f.logo_media_id } : {}),
  };
}

/** The company's legal and contact details. Used to open a business and to edit it. */
export function BusinessForm({ value, onChange, errors = {}, disabled }: {
  value: BusinessFields; onChange(v: BusinessFields): void; errors?: Record<string, string>; disabled?: boolean;
}) {
  const t = useTranslations("business");
  const set = <K extends keyof BusinessFields>(k: K, v: BusinessFields[K]) => onChange({ ...value, [k]: v });
  const input = (k: keyof BusinessFields, opts: { type?: string; dir?: "ltr"; placeholder?: string; required?: boolean; max?: number } = {}) => (
    <input className={`field ${errors[k] ? "border-danger" : ""}`} value={value[k]} disabled={disabled} required={opts.required}
           type={opts.type ?? "text"} dir={opts.dir} placeholder={opts.placeholder} maxLength={opts.max ?? 200}
           onChange={(e) => set(k, e.target.value as never)} />
  );

  return (
    <div className="space-y-6">
      <LogoField value={value} onChange={onChange} error={errors.logo_media_id} disabled={disabled} />
      <fieldset className="space-y-2" disabled={disabled}>
        <legend className="label">{t("kind")}</legend>
        <div className="flex flex-wrap gap-2">
          {ORG_KINDS.map((k) => (
            <button key={k} type="button" onClick={() => set("kind", k)} aria-pressed={value.kind === k}
                    className={`chip h-10 px-4 ${value.kind === k ? "chip-on" : ""}`}>{t(`kinds.${k}`)}</button>
          ))}
        </div>
      </fieldset>
      <div className="grid gap-4 sm:grid-cols-2">
        <Row label={t("legalName")} hint={t("legalNameHint")} error={errors.legal_name}>{input("legal_name", { required: true })}</Row>
        <Row label={t("tradeName")} hint={t("tradeNameHint")}>{input("trade_name", { max: 120 })}</Row>
        <Row label={t("registration")} hint={t("registrationHint")} error={errors.registration_number}>
          {input("registration_number", { dir: "ltr", placeholder: "L12345678A", max: 40 })}
        </Row>
        <Row label={t("vat")}>{input("vat_number", { dir: "ltr", max: 40 })}</Row>
        <Row label={t("website")} hint={t("websiteHint")}>{input("website", { type: "url", dir: "ltr", placeholder: "https://", max: 300 })}</Row>
        <Row label={t("phone")}>{input("phone", { type: "tel", dir: "ltr", max: 40 })}</Row>
        <Row label={t("address")} className="sm:col-span-2">{input("address", { max: 300 })}</Row>
        <Row label={t("industry")}>{input("industry", { max: 80 })}</Row>
        <Row label={t("employees")}>
          <select className="field" value={value.employees_range} disabled={disabled} onChange={(e) => set("employees_range", e.target.value)}>
            <option value="">—</option>
            {EMPLOYEES.map((e) => <option key={e} value={e}>{e}</option>)}
          </select>
        </Row>
      </div>
    </div>
  );
}

/** Square company logo: shown on every listing card, the company page and in chats. */
function LogoField({ value, onChange, error, disabled }: {
  value: BusinessFields; onChange(v: BusinessFields): void; error?: string; disabled?: boolean;
}) {
  const t = useTranslations("business");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setFailed(false);
    const preview = URL.createObjectURL(file);
    try {
      const out = await uploadMedia(file, "image", file.type || "image/png", api, "avatar");
      onChange({ ...value, logo_media_id: out.asset_id, logo_preview: preview });
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  const src = value.logo_preview || null;
  return (
    <div className="flex items-center gap-4">
      <label className={`relative flex h-24 w-24 shrink-0 cursor-pointer items-center justify-center overflow-hidden rounded-2xl border-2 border-dashed ${error ? "border-danger" : "border-line-strong hover:border-cobalt"} bg-canvas`}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {src ? <img src={src} alt="" className="h-full w-full object-cover" /> : busy ? <Loader2 className="animate-spin text-ink-faint" /> : <ImagePlus className="text-ink-faint" />}
        <input type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" disabled={disabled || busy}
               onChange={(e) => { void pick(e.target.files?.[0]); e.target.value = ""; }} />
      </label>
      <div>
        <p className="font-semibold">{t("logo")} <span className="text-danger">*</span></p>
        <p className="text-sm text-ink-soft">{t("logoHint")}</p>
        {(error || failed) && <p className="mt-1 text-sm text-danger">{failed ? t("logoFailed") : t("logoRequired")}</p>}
      </div>
    </div>
  );
}

export function logoPreviewOf(key: string | null | undefined): string {
  return mediaUrl(key ?? null) ?? "";
}

function Row({ label, hint, error, className = "", children }: { label: string; hint?: string; error?: string; className?: string; children: ReactNode }) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {error ? <span className="mt-1 block text-sm text-danger">{error}</span> : hint && <span className="hint block">{hint}</span>}
    </label>
  );
}
