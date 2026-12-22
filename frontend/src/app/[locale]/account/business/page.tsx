"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, BarChart3, Building2, Check, ExternalLink, Loader2, Mail, PartyPopper, Phone, ShieldCheck, UsersRound } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { BusinessForm, businessBody, EMPTY_BUSINESS, logoPreviewOf, type BusinessFields } from "@/components/account/BusinessForm";
import { CompanyPhoneCard } from "@/components/account/CompanyPhoneCard";
import { Link, useRouter } from "@/i18n/routing";
import { isSeller } from "@/lib/agency";
import { api, ApiError } from "@/lib/api";
import { useWorkspace } from "@/lib/workspace";

interface Business {
  account_id: string; organization_id: string; kind: BusinessFields["kind"]; legal_name: string; trade_name: string | null;
  display_name: string; handle: string | null; registration_number: string | null; vat_number: string | null;
  website: string | null; phone: string | null; address: string | null; industry: string | null; employees_range: string | null;
  business_email: string | null; email_domain: string | null; domain_verified: boolean; verified: boolean; logo_key?: string | null; has_logo?: boolean;
  my_role: string; members: number;
  contact_phone: string | null; phone_verified: boolean; show_phone: boolean;
}

export default function CompanyPage() {
  return <Suspense><Company /></Suspense>;
}

/** The company behind the business account: details, company e-mail on its own domain, team at a glance. */
function Company() {
  const t = useTranslations("business");
  const ws = useWorkspace();
  const router = useRouter();
  const params = useSearchParams();
  const qc = useQueryClient();
  const q = useQuery({
    queryKey: ["business", ws.business?.account_id],
    queryFn: () => api<Business>("/v1/business"),
    enabled: ws.mode === "business",
  });
  const [form, setForm] = useState<BusinessFields>(EMPTY_BUSINESS);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "error">("idle");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (ws.ready && ws.mode !== "business") router.replace(ws.businesses.length ? "/account" : "/account/business/new");
  }, [ws.ready, ws.mode, ws.businesses.length, router]);

  useEffect(() => {
    const b = q.data;
    if (!b) return;
    setForm({
      kind: b.kind, legal_name: b.legal_name, trade_name: b.trade_name ?? "", registration_number: b.registration_number ?? "",
      vat_number: b.vat_number ?? "", website: b.website ?? "", phone: b.phone ?? "", address: b.address ?? "",
      industry: b.industry ?? "", employees_range: b.employees_range ?? "",
      logo_media_id: "", logo_preview: logoPreviewOf(b.logo_key),
    });
  }, [q.data]);

  if (!q.data) return <div className="space-y-4"><div className="skeleton h-28" /><div className="skeleton h-96" /></div>;
  const b = q.data;
  const manage = b.my_role === "owner" || b.my_role === "admin";

  async function save(e: FormEvent) {
    e.preventDefault();
    setState("saving");
    setError(null);
    try {
      const out = await api<Business>("/v1/business", { method: "PATCH", body: businessBody(form) });
      qc.setQueryData(["business", ws.business?.account_id], out);
      await ws.refresh();
      setState("saved");
    } catch (err) {
      setState("error");
      setError(err instanceof ApiError ? (err.problem.code === "org_exists" ? t("errors.orgExists") : err.problem.title) : t("errors.network"));
    }
  }

  return (
    <div className="space-y-6">
      {params.get("welcome") && (
        <div className="panel flex items-start gap-3 border-cobalt/40 bg-cobalt-tint/50 p-4">
          <PartyPopper size={20} className="mt-0.5 shrink-0 text-cobalt" />
          <div>
            <p className="font-semibold">{t("welcomeTitle", { name: b.display_name })}</p>
            <p className="text-sm text-ink-soft">{b.has_logo === false && manage ? t("welcomeSetup") : t("welcomeBody")}</p>
          </div>
        </div>
      )}

      <header className="flex flex-wrap items-center gap-3">
        <div className="me-auto flex items-center gap-3">
          <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink/5"><Building2 size={22} /></span>
          <div>
            <h1 className="text-[28px] font-bold leading-tight">{b.display_name}</h1>
            <p className="flex items-center gap-1.5 text-sm text-ink-soft">
              {t(`kinds.${b.kind}`)}
              {b.domain_verified && <span className="inline-flex items-center gap-1 text-cobalt"><BadgeCheck size={14} /> {t("domainBadge", { domain: b.email_domain ?? "" })}</span>}
            </p>
          </div>
        </div>
        {isSeller(b.my_role) && <Link href="/account/business/performance" className="btn-outline h-11"><BarChart3 size={16} /> {t("performanceLink")}</Link>}
        <Link href={`/u/${b.handle ?? b.account_id}`} className="btn-outline h-11"><ExternalLink size={16} /> {t("viewPublic")}</Link>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon={Phone} label={t("stat.phone")} value={b.phone_verified ? t("stat.verified") : t("stat.notVerified")} good={b.phone_verified} />
        <Stat icon={Mail} label={t("stat.domain")} value={b.domain_verified ? t("stat.verified") : t("stat.notVerified")} good={b.domain_verified} />
        <Stat icon={ShieldCheck} label={t("stat.business")} value={b.verified ? t("stat.verified") : t("stat.pending")} good={b.verified} />
        <Link href="/account/business/team" className="block"><Stat icon={UsersRound} label={t("stat.team")} value={t("stat.members", { n: b.members })} good /></Link>
      </div>

      <CompanyPhoneCard business={b} canManage={manage}
                        onChange={(out) => { qc.setQueryData(["business", ws.business?.account_id], out); }} />

      {manage && <DomainCard business={b} onVerified={(out) => { qc.setQueryData(["business", ws.business?.account_id], out); void ws.refresh(); }} />}

      <form id="company-details" onSubmit={save} className="card space-y-6 p-6 sm:p-7">
        <div>
          <h2 className="text-xl font-bold">{t("detailsTitle")}</h2>
          <p className="text-sm text-ink-soft">{manage ? t("detailsIntro") : t("readOnlyNote")}</p>
        </div>
        {manage && b.has_logo === false && (
          <p className="rounded-lg bg-cobalt-tint/60 p-3 text-sm" role="status">{t("logoMissing")}</p>
        )}
        <BusinessForm value={form} onChange={(v) => { setForm(v); setState("idle"); }} disabled={!manage || state === "saving"} />
        {manage && (
          <div className="flex items-center gap-3">
            <button type="submit" className="btn-primary" disabled={state === "saving"}>
              {state === "saving" ? <Loader2 size={18} className="animate-spin" /> : state === "saved" ? <Check size={18} /> : null}
              {state === "saved" ? t("saved") : t("save")}
            </button>
            {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          </div>
        )}
      </form>
    </div>
  );
}

function Stat({ icon: Icon, label, value, good }: { icon: typeof Mail; label: string; value: string; good: boolean }) {
  return (
    <div className="panel flex items-center gap-3 p-4">
      <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${good ? "bg-cobalt-tint text-cobalt" : "bg-ink/5 text-ink-soft"}`}><Icon size={18} /></span>
      <div>
        <p className="text-[13px] text-ink-soft">{label}</p>
        <p className="font-semibold">{value}</p>
      </div>
    </div>
  );
}

/** Prove the company owns its domain: a 6-digit code sent to an address at that domain. */
function DomainCard({ business, onVerified }: { business: Business; onVerified(b: Business): void }) {
  const t = useTranslations("business");
  const [email, setEmail] = useState(business.business_email ?? "");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(!business.domain_verified);

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ challenge_id: string }>("/v1/business/email/request", { method: "POST", body: { email } });
      setChallenge(out.challenge_id);
      setCode("");
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(c === "free_mail_domain" ? t("domain.freeMail") : c === "domain_mismatch" ? t("domain.mismatch")
        : c === "rate_limited" ? t("domain.wait") : err instanceof ApiError ? err.problem.title : t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  async function confirm(e: FormEvent) {
    e.preventDefault();
    if (!challenge) return;
    setBusy(true);
    setError(null);
    try {
      const out = await api<Business>("/v1/business/email/confirm", { method: "POST", body: { challenge_id: challenge, code } });
      onVerified(out);
      setChallenge(null);
      setEditing(false);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(c === "otp_wrong" ? t("domain.wrongCode") : c === "otp_expired" || c === "otp_locked" ? t("domain.expired")
        : err instanceof ApiError ? err.problem.title : t("errors.network"));
    } finally {
      setBusy(false);
    }
  }

  if (!editing) {
    return (
      <section className="panel flex flex-wrap items-center gap-3 p-5">
        <BadgeCheck size={22} className="text-cobalt" />
        <div className="me-auto">
          <p className="font-semibold">{t("domain.doneTitle", { domain: business.email_domain ?? "" })}</p>
          <p className="text-sm text-ink-soft">{business.business_email}</p>
        </div>
        <button type="button" className="btn-ghost h-10" onClick={() => setEditing(true)}>{t("domain.change")}</button>
      </section>
    );
  }

  return (
    <section className="card space-y-4 p-6 sm:p-7">
      <div className="flex items-start gap-3">
        <Mail size={22} className="mt-1 shrink-0 text-cobalt" />
        <div>
          <h2 className="text-xl font-bold">{t("domain.title")}</h2>
          <p className="text-sm text-ink-soft">{t("domain.intro")}</p>
        </div>
      </div>
      {!challenge ? (
        <form onSubmit={send} className="flex flex-col gap-3 sm:flex-row">
          <input className="field sm:flex-1" type="email" dir="ltr" required value={email} placeholder={t("domain.placeholder")}
                 onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
          <button type="submit" className="btn-primary sm:w-auto" disabled={busy || !email.includes("@")}>
            {busy && <Loader2 size={18} className="animate-spin" />} {t("domain.send")}
          </button>
        </form>
      ) : (
        <form onSubmit={confirm} className="space-y-3">
          <p className="text-sm">{t("domain.sentTo", { email })}</p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input className="field text-center text-lg tracking-[0.4em] sm:w-56" inputMode="numeric" autoComplete="one-time-code" dir="ltr"
                   maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
            <button type="submit" className="btn-primary sm:w-auto" disabled={busy || code.length !== 6}>
              {busy && <Loader2 size={18} className="animate-spin" />} {t("domain.verify")}
            </button>
            <button type="button" className="btn-ghost sm:w-auto" onClick={() => setChallenge(null)}>{t("domain.otherEmail")}</button>
          </div>
        </form>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      {business.website && <p className="text-[13px] text-ink-faint">{t("domain.websiteNote", { site: business.website })}</p>}
    </section>
  );
}
