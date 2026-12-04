"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, LocateFixed, Plus, Trash2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { ImageField } from "@/components/account/ImageField";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { MyProfile } from "@/lib/types";

const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
const SOCIAL = ["website", "facebook", "instagram", "tiktok", "youtube", "linkedin"] as const;
const LANGS = ["sq", "en", "it", "ar", "el", "de", "fr", "tr"] as const;
const SPECIALTIES = ["sales", "rentals", "luxury", "commercial", "land", "new_builds", "holiday"] as const;

interface Me { accounts: { id: string; kind: string; display_name: string; role: string | null }[] }
type Hours = Partial<Record<(typeof DAYS)[number], [string, string][]>>;

/** Edit your public profile: photo (people) or logo + cover (businesses), story, hours, links, licence. */
export default function ProfileEditor() {
  const t = useTranslations("profileEdit");
  const st = useTranslations("sellerType");
  const tp = useTranslations("profile");
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ["me-accounts"], queryFn: () => api<Me>("/v1/me") });
  const editable = (me.data?.accounts ?? []).filter((a) => a.kind === "individual" || ["owner", "admin", "manager"].includes(a.role ?? ""));
  const [acting, setActing] = useState<string | undefined>(undefined);
  const current = editable.find((a) => a.id === acting) ?? editable[0];
  const actingHeader = current?.kind === "organization" ? current.id : undefined;
  const q = useQuery({
    queryKey: ["my-profile", current?.id],
    queryFn: () => api<MyProfile>("/v1/me/profile", { actingAccount: actingHeader }),
    enabled: Boolean(current),
  });

  const [form, setForm] = useState<Record<string, unknown>>({});
  const [hours, setHours] = useState<Hours>({});
  const [social, setSocial] = useState<Record<string, string>>({});
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const p = q.data?.profile;

  useEffect(() => {
    if (!q.data) return;
    const pr = q.data.profile;
    setForm({
      display_name: pr.name, handle: pr.handle ?? "", tagline: pr.tagline ?? "", bio: pr.bio ?? "", languages: pr.languages,
      seller_type: pr.seller_type, public_address: pr.public_address ?? "", public_lat: pr.map?.lat ?? null, public_lng: pr.map?.lng ?? null,
      show_phone: q.data.show_phone, is_public: q.data.is_public, license_number: pr.license?.number ?? "",
      license_authority: pr.license?.authority ?? "", specialties: pr.specialties,
      trade_name: pr.organization?.trade_name ?? "", website: pr.organization?.website ?? "",
      founded_year: pr.organization?.founded_year ?? "", employees_range: pr.organization?.employees_range ?? "",
    });
    setHours(pr.opening_hours as Hours);
    setSocial(Object.fromEntries(Object.entries(pr.social_links).filter(([k]) => k !== "website" || !pr.organization)));
  }, [q.data]);

  if (!current || !p) return <div className="space-y-4"><div className="skeleton h-40" /><div className="skeleton h-72" /></div>;
  const business = p.kind === "organization";
  const broker = form.seller_type === "broker";
  const set = (k: string, v: unknown) => { setForm((f) => ({ ...f, [k]: v })); setState("idle"); };
  const str = (k: string) => (typeof form[k] === "string" ? (form[k] as string) : "");

  async function save(e?: FormEvent, extra: Record<string, unknown> = {}) {
    e?.preventDefault();
    setState("saving");
    setError(null);
    const body: Record<string, unknown> = {
      display_name: str("display_name") || undefined,
      handle: str("handle") || undefined,
      tagline: str("tagline") || null,
      bio: str("bio") || null,
      languages: form.languages,
      public_address: str("public_address") || null,
      public_lat: form.public_lat, public_lng: form.public_lng,
      show_phone: form.show_phone, is_public: form.is_public,
      opening_hours: business ? hours : undefined,
      social_links: Object.fromEntries(Object.entries(social).filter(([, v]) => v.trim())),
      ...extra,
    };
    if (!business) {
      body.seller_type = form.seller_type;
      if (broker) Object.assign(body, { license_number: str("license_number") || null, license_authority: str("license_authority") || null, specialties: form.specialties });
    } else {
      Object.assign(body, {
        trade_name: str("trade_name") || null, website: str("website") || null,
        founded_year: form.founded_year ? Number(form.founded_year) : null, employees_range: form.employees_range || null,
      });
    }
    try {
      const out = await api<MyProfile>("/v1/me/profile", { method: "PATCH", body, actingAccount: actingHeader });
      qc.setQueryData(["my-profile", current?.id], out);
      setState("saved");
    } catch (err) {
      setState("error");
      setError(err instanceof ApiError ? (err.problem.code === "handle_taken" ? t("handleTaken") : err.problem.title) : t("saveFailed"));
    }
  }

  const c = q.data!.completeness;
  return (
    <form onSubmit={save} className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="me-auto text-[30px] font-bold">{t("title")}</h1>
        {editable.length > 1 && (
          <select className="field h-11 w-auto" value={current.id} onChange={(e) => setActing(e.target.value)} aria-label={t("whichAccount")}>
            {editable.map((a) => <option key={a.id} value={a.id}>{a.display_name}</option>)}
          </select>
        )}
        <Link href={`/u/${p.handle ?? p.id}`} className="btn-outline h-11"><ExternalLink size={16} /> {t("viewPublic")}</Link>
      </div>

      <div className="panel flex items-center gap-4 p-4">
        <div className="relative h-14 w-14 shrink-0">
          <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90">
            <circle cx="18" cy="18" r="15.5" fill="none" stroke="var(--color-line)" strokeWidth="4" />
            <circle cx="18" cy="18" r="15.5" fill="none" stroke="var(--color-cobalt)" strokeWidth="4" strokeLinecap="round"
                    strokeDasharray={`${(c.percent / 100) * 97.4} 97.4`} />
          </svg>
          <span className="absolute inset-0 flex items-center justify-center text-sm font-bold tabular">{c.percent}%</span>
        </div>
        <div>
          <p className="font-semibold">{c.percent === 100 ? t("complete") : t("completeness")}</p>
          <p className="text-sm text-ink-soft">{c.missing.length ? c.missing.map((m) => t(`missing.${m}`)).join(", ") : t("completeBody")}</p>
        </div>
      </div>

      <section className="panel space-y-5 p-5 sm:p-6">
        <h2 className="text-lg font-bold">{t("pictures")}</h2>
        <ImageField purpose={business ? "logo" : "avatar"} shape={business ? "square" : "round"} actingAccount={actingHeader}
                    label={business ? t("logo") : t("photo")} current={p.avatar.medium ?? p.avatar.large}
                    onUploaded={(id) => void save(undefined, { avatar_media_id: id })} onRemove={() => void save(undefined, { remove_avatar: true })} />
        {business && (
          <ImageField purpose="cover" shape="wide" actingAccount={actingHeader} label={t("cover")} current={p.cover.medium}
                      onUploaded={(id) => void save(undefined, { cover_media_id: id })} onRemove={() => void save(undefined, { remove_cover: true })} />
        )}
      </section>

      <section className="panel grid gap-5 p-5 sm:grid-cols-2 sm:p-6">
        <h2 className="text-lg font-bold sm:col-span-2">{t("basics")}</h2>
        <Field label={business ? t("businessName") : t("name")}>
          <input className="field" value={str("display_name")} onChange={(e) => set("display_name", e.target.value)} maxLength={80} required />
        </Field>
        <Field label={t("handle")} hint={t("handleHint", { handle: str("handle") || "your-name" })}>
          <div className="flex items-center rounded-[var(--radius-control)] border border-line-strong bg-surface focus-within:border-cobalt focus-within:ring-4 focus-within:ring-cobalt/12">
            <span className="ps-4 text-ink-faint" dir="ltr">vendii/u/</span>
            <input className="h-12 min-w-0 flex-1 bg-transparent pe-4 outline-none" dir="ltr" value={str("handle")} pattern="[a-z0-9][a-z0-9-]{1,30}[a-z0-9]"
                   onChange={(e) => set("handle", e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, ""))} />
          </div>
        </Field>
        <Field label={t("tagline")} className="sm:col-span-2" hint={t("taglineHint")}>
          <input className="field" value={str("tagline")} maxLength={120} onChange={(e) => set("tagline", e.target.value)} dir="auto" />
        </Field>
        <Field label={business ? t("aboutBusiness") : t("about")} className="sm:col-span-2">
          <textarea className="field" rows={5} value={str("bio")} maxLength={2000} onChange={(e) => set("bio", e.target.value)} dir="auto" />
        </Field>
        <Field label={t("languages")} className="sm:col-span-2">
          <div className="flex flex-wrap gap-2">
            {LANGS.map((l) => {
              const on = (form.languages as string[] | undefined)?.includes(l);
              return (
                <button key={l} type="button" aria-pressed={on} className={`chip ${on ? "chip-on" : ""}`}
                        onClick={() => set("languages", on ? (form.languages as string[]).filter((x) => x !== l) : [...((form.languages as string[]) ?? []), l])}>
                  {on && <Check size={14} />} {l.toUpperCase()}
                </button>
              );
            })}
          </div>
        </Field>
      </section>

      {!business && (
        <section className="panel space-y-4 p-5 sm:p-6">
          <h2 className="text-lg font-bold">{t("iSellAs")}</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            {(["private", "broker"] as const).map((k) => (
              <label key={k} className={`flex cursor-pointer gap-3 rounded-[var(--radius-control)] border p-4 ${form.seller_type === k ? "border-cobalt bg-cobalt-tint" : "border-line-strong"}`}>
                <input type="radio" name="seller_type" checked={form.seller_type === k} onChange={() => set("seller_type", k)} className="mt-1 accent-[var(--color-cobalt)]" />
                <span><span className="block font-semibold">{st(k)}</span><span className="text-sm text-ink-soft">{t(`typeHint.${k}`)}</span></span>
              </label>
            ))}
          </div>
          {broker && (
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label={t("licenseNumber")} hint={p.license ? tp(`licenseStatus.${p.license.status}`) : t("licenseHint")}>
                <input className="field" value={str("license_number")} maxLength={60} onChange={(e) => set("license_number", e.target.value)} />
              </Field>
              <Field label={t("licenseAuthority")}>
                <input className="field" value={str("license_authority")} maxLength={120} onChange={(e) => set("license_authority", e.target.value)} />
              </Field>
              <Field label={t("specialties")} className="sm:col-span-2">
                <div className="flex flex-wrap gap-2">
                  {SPECIALTIES.map((s) => {
                    const list = (form.specialties as string[]) ?? [];
                    const on = list.includes(s);
                    return (
                      <button key={s} type="button" aria-pressed={on} className={`chip ${on ? "chip-on" : ""}`}
                              onClick={() => set("specialties", on ? list.filter((x) => x !== s) : [...list, s])}>{t(`specialty.${s}`)}</button>
                    );
                  })}
                </div>
              </Field>
            </div>
          )}
        </section>
      )}

      {business && (
        <section className="panel grid gap-5 p-5 sm:grid-cols-2 sm:p-6">
          <h2 className="text-lg font-bold sm:col-span-2">{t("business")}</h2>
          <Field label={t("tradeName")}><input className="field" value={str("trade_name")} onChange={(e) => set("trade_name", e.target.value)} /></Field>
          <Field label={t("website")}><input className="field" type="url" dir="ltr" placeholder="https://" value={str("website")} onChange={(e) => set("website", e.target.value)} /></Field>
          <Field label={t("founded")}><input className="field" inputMode="numeric" value={String(form.founded_year ?? "")} onChange={(e) => set("founded_year", e.target.value.replace(/\D/g, "").slice(0, 4))} /></Field>
          <Field label={t("employees")}>
            <select className="field" value={str("employees_range")} onChange={(e) => set("employees_range", e.target.value)}>
              <option value="">—</option>
              {["1", "2-10", "11-50", "51-200", "201-1000", "1000+"].map((r) => <option key={r}>{r}</option>)}
            </select>
          </Field>
          <Field label={t("address")} className="sm:col-span-2" hint={t("addressHint")}>
            <div className="flex gap-2">
              <input className="field" value={str("public_address")} maxLength={200} onChange={(e) => set("public_address", e.target.value)} dir="auto" />
              <button type="button" className="btn-outline shrink-0" onClick={() => navigator.geolocation?.getCurrentPosition(
                (pos) => { set("public_lat", Number(pos.coords.latitude.toFixed(6))); set("public_lng", Number(pos.coords.longitude.toFixed(6))); })}>
                <LocateFixed size={16} /> {form.public_lat != null ? t("pinned") : t("pinHere")}
              </button>
            </div>
          </Field>
          <div className="sm:col-span-2">
            <p className="label">{t("hours")}</p>
            <div className="divide-y divide-line rounded-[var(--radius-control)] border border-line">
              {DAYS.map((d) => {
                const spans = hours[d] ?? [];
                return (
                  <div key={d} className="flex flex-wrap items-center gap-3 p-3">
                    <span className="w-24 font-medium">{tp(`days.${d}`)}</span>
                    {spans.length === 0 && <span className="text-sm text-ink-soft">{tp("closed")}</span>}
                    {spans.map(([a, b], i) => (
                      <span key={i} className="flex items-center gap-1.5">
                        <input type="time" className="field h-10 w-28 px-2" value={a} aria-label={t("opens")}
                               onChange={(e) => setHours((h) => ({ ...h, [d]: spans.map((s, j) => (j === i ? [e.target.value, s[1]] : s)) }))} />
                        <span aria-hidden>–</span>
                        <input type="time" className="field h-10 w-28 px-2" value={b} aria-label={t("closes")}
                               onChange={(e) => setHours((h) => ({ ...h, [d]: spans.map((s, j) => (j === i ? [s[0], e.target.value] : s)) }))} />
                        <button type="button" className="btn-icon h-9 w-9" aria-label={t("remove")}
                                onClick={() => setHours((h) => ({ ...h, [d]: spans.filter((_, j) => j !== i) }))}><Trash2 size={15} /></button>
                      </span>
                    ))}
                    {spans.length < 2 && (
                      <button type="button" className="chip ms-auto h-8" onClick={() => setHours((h) => ({ ...h, [d]: [...spans, ["09:00", "18:00"]] }))}>
                        <Plus size={14} /> {t("addHours")}
                      </button>
                    )}
                  </div>
                );
              })}
            </div>
          </div>
        </section>
      )}

      <section className="panel grid gap-4 p-5 sm:grid-cols-2 sm:p-6">
        <h2 className="text-lg font-bold sm:col-span-2">{t("links")}</h2>
        {SOCIAL.filter((k) => !(business && k === "website")).map((k) => (
          <Field key={k} label={k[0]!.toUpperCase() + k.slice(1)}>
            <input className="field" type="url" dir="ltr" placeholder="https://" value={social[k] ?? ""}
                   onChange={(e) => { setSocial((s) => ({ ...s, [k]: e.target.value })); setState("idle"); }} />
          </Field>
        ))}
      </section>

      <section className="panel space-y-3 p-5 sm:p-6">
        <h2 className="text-lg font-bold">{t("privacy")}</h2>
        <Toggle checked={Boolean(form.show_phone)} onChange={(v) => set("show_phone", v)} label={t("showPhone")} hint={t("showPhoneHint")} />
        <Toggle checked={Boolean(form.is_public)} onChange={(v) => set("is_public", v)} label={t("isPublic")} hint={t("isPublicHint")} />
      </section>

      <div className="sticky bottom-4 z-10 flex items-center gap-3 rounded-[var(--radius-card)] bg-surface p-3 shadow-[var(--shadow-float)]">
        <p className="me-auto px-2 text-sm" role="status">
          {state === "saved" ? <span className="text-trust">{t("saved")}</span> : state === "error" ? <span className="text-danger">{error}</span> : t("unsaved")}
        </p>
        <button className="btn-primary" disabled={state === "saving"}>{t("save")}</button>
      </div>
    </form>
  );
}

function Field({ label, hint, className = "", children }: { label: string; hint?: string; className?: string; children: ReactNode }) {
  return (
    <label className={`block ${className}`}>
      <span className="label">{label}</span>
      {children}
      {hint && <span className="hint block">{hint}</span>}
    </label>
  );
}

function Toggle({ checked, onChange, label, hint }: { checked: boolean; onChange(v: boolean): void; label: string; hint: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-4">
      <span className="min-w-0 flex-1"><span className="block font-medium">{label}</span><span className="text-sm text-ink-soft">{hint}</span></span>
      <button type="button" role="switch" aria-checked={checked} onClick={() => onChange(!checked)}
              className={`relative mt-1 h-7 w-12 shrink-0 rounded-full transition-colors ${checked ? "bg-cobalt" : "bg-line-strong"}`}>
        <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? "start-6" : "start-1"}`} />
      </button>
    </label>
  );
}
