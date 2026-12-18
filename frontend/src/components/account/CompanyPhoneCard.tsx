"use client";

import { Check, Loader2, Phone, Trash2, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { WhatsAppIcon } from "../listing/ListingExtras";

/** What the company page knows about the company number. */
export interface CompanyPhoneState {
  contact_phone: string | null;
  phone_verified: boolean;
}

/**
 * The number buyers reach the company on. It is proven by a WhatsApp code, or copied from the manager's own verified
 * number. Every company listing uses it, whoever on the team posted it.
 */
export function CompanyPhoneCard<B extends CompanyPhoneState>({ business, canManage, onChange }: {
  business: B; canManage: boolean; onChange(b: B): void;
}) {
  const t = useTranslations("business.companyPhone");
  const [editing, setEditing] = useState(!business.phone_verified);
  const [phone, setPhone] = useState("");
  const [challenge, setChallenge] = useState<{ id: string; phone: string } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<"send" | "confirm" | "mine" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);

  function explain(err: unknown): string {
    const c = err instanceof ApiError ? err.problem.code : "";
    switch (c) {
      case "bad_phone": return t("badPhone");
      case "rate_limited": return t("wait");
      case "whatsapp_unavailable": return t("whatsappOff");
      case "code_not_sent": return t("notSent");
      case "otp_wrong": return t("wrongCode");
      case "otp_expired":
      case "otp_locked": return t("expired");
      case "phone_unverified": return t("mineUnverified");
      default: return err instanceof ApiError ? err.problem.title : t("network");
    }
  }

  async function run<T>(what: NonNullable<typeof busy>, call: () => Promise<T>): Promise<T | null> {
    setBusy(what);
    setError(null);
    try {
      return await call();
    } catch (err) {
      setError(explain(err));
      return null;
    } finally {
      setBusy(null);
    }
  }

  function done(out: B | null) {
    if (!out) return;
    onChange(out);
    setChallenge(null);
    setCode("");
    setEditing(!out.phone_verified);
  }

  async function send(e: FormEvent) {
    e.preventDefault();
    const out = await run("send", () => api<{ challenge_id: string; phone: string }>("/v1/business/phone/request",
      { method: "POST", body: { phone: phone.trim() } }));
    if (out) { setChallenge({ id: out.challenge_id, phone: out.phone }); setCode(""); }
  }

  async function confirm(e: FormEvent) {
    e.preventDefault();
    if (!challenge) return;
    done(await run("confirm", () => api<B>("/v1/business/phone/confirm",
      { method: "POST", body: { challenge_id: challenge.id, code } })));
  }

  async function copyMine() {
    done(await run("mine", () => api<B>("/v1/business/phone/use-mine", { method: "POST" })));
  }

  async function remove() {
    if (!window.confirm(t("removeConfirm"))) return;
    const out = await run("remove", () => api<B>("/v1/business/phone", { method: "DELETE" }));
    if (out) { onChange(out); setEditing(true); }
  }

  if (!canManage) {
    return (
      <section className="panel flex flex-wrap items-center gap-3 p-5">
        <Phone size={20} className={business.phone_verified ? "text-cobalt" : "text-ink-soft"} />
        <div className="me-auto">
          <p className="font-semibold">{business.phone_verified ? t("doneTitle") : t("missingTitle")}</p>
          <p className="text-sm text-ink-soft">
            {business.phone_verified ? <span dir="ltr" className="tabular">{business.contact_phone}</span> : t("askManager")}
          </p>
        </div>
      </section>
    );
  }

  if (!editing && business.phone_verified) {
    return (
      <section className="panel flex flex-wrap items-center gap-3 p-5">
        <span className="badge-trust"><Check size={14} /> {t("verified")}</span>
        <div className="me-auto">
          <p className="font-semibold">{t("doneTitle")}</p>
          <p className="text-sm text-ink-soft"><span dir="ltr" className="tabular">{business.contact_phone}</span> · {t("usedOnAll")}</p>
        </div>
        <button type="button" className="btn-ghost h-10" onClick={() => setEditing(true)}>{t("change")}</button>
        <button type="button" className="btn-ghost h-10 text-danger" onClick={() => void remove()} disabled={busy !== null}>
          {busy === "remove" ? <Loader2 size={16} className="animate-spin" /> : <Trash2 size={16} />} {t("remove")}
        </button>
        {error && <p className="w-full rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      </section>
    );
  }

  return (
    <section className="card space-y-4 p-6 sm:p-7">
      <div className="flex items-start gap-3">
        <span className="mt-1 shrink-0 text-cobalt"><WhatsAppIcon size={22} /></span>
        <div>
          <h2 className="text-xl font-bold">{t("title")}</h2>
          <p className="text-sm text-ink-soft">{t("intro")}</p>
        </div>
      </div>

      {!challenge ? (
        <>
          <form onSubmit={send} className="flex flex-col gap-3 sm:flex-row">
            <input className="field sm:flex-1" type="tel" inputMode="tel" dir="ltr" autoComplete="tel" required value={phone}
                   placeholder="069 123 4567" onChange={(e) => setPhone(e.target.value)} />
            <button type="submit" className="btn-primary sm:w-auto" disabled={busy !== null || phone.trim().length < 6}>
              {busy === "send" && <Loader2 size={18} className="animate-spin" />} {t("send")}
            </button>
          </form>
          <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <p className="me-auto text-sm text-ink-soft">{t("mineHint")}</p>
            <button type="button" className="btn-outline h-10" onClick={() => void copyMine()} disabled={busy !== null}>
              {busy === "mine" ? <Loader2 size={16} className="animate-spin" /> : <UserRound size={16} />} {t("useMine")}
            </button>
            {business.phone_verified && (
              <button type="button" className="btn-ghost h-10" onClick={() => { setEditing(false); setError(null); }}>{t("cancel")}</button>
            )}
          </div>
        </>
      ) : (
        <form onSubmit={confirm} className="space-y-3">
          <p className="text-sm">{t("sentTo", { phone: challenge.phone })}</p>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input className="field text-center text-lg tracking-[0.4em] sm:w-56" inputMode="numeric" autoComplete="one-time-code"
                   dir="ltr" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
            <button type="submit" className="btn-primary sm:w-auto" disabled={busy !== null || code.length !== 6}>
              {busy === "confirm" && <Loader2 size={18} className="animate-spin" />} {t("verify")}
            </button>
            <button type="button" className="btn-ghost sm:w-auto" onClick={() => { setChallenge(null); setError(null); }}>{t("otherNumber")}</button>
          </div>
        </form>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}
