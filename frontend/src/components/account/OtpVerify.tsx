"use client";

import { Check, Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { api, ApiError } from "@/lib/api";
import { WhatsAppIcon } from "../listing/ListingExtras";

/** Two-step check: send a code (WhatsApp for phones, Resend email for addresses), type it back. */
export function OtpVerify({ kind, current, verified, onDone }: {
  kind: "phone" | "email"; current: string | null; verified: boolean; onDone(): void;
}) {
  const t = useTranslations("verify");
  const [dest, setDest] = useState(current ?? "");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState(!verified);

  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ challenge_id: string }>("/v1/auth/otp/request", {
        method: "POST",
        body: { channel: kind === "phone" ? "whatsapp" : "email", destination: dest.trim(), purpose: kind === "phone" ? "verify_phone" : "verify_email" },
      });
      setChallenge(r.challenge_id);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("failed"));
    } finally {
      setBusy(false);
    }
  }

  async function confirm(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/v1/auth/otp/verify", { method: "POST", body: { challenge_id: challenge, code } });
      setChallenge(null);
      setEditing(false);
      onDone();
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("wrongCode"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel p-5 sm:p-6">
      <div className="flex items-start gap-3">
        <div className="me-auto">
          <h2 className="flex items-center gap-2 text-lg font-bold">
            {kind === "phone" && <WhatsAppIcon size={18} />} {t(kind === "phone" ? "phoneTitle" : "emailTitle")}
          </h2>
          <p className="text-sm text-ink-soft">{t(kind === "phone" ? "phoneWhy" : "emailWhy")}</p>
        </div>
        {verified && !editing && <span className="badge-trust"><Check size={14} /> {t("verified")}</span>}
      </div>
      {verified && !editing ? (
        <div className="mt-4 flex items-center gap-3">
          <span className="font-medium tabular" dir="ltr">{current}</span>
          <button type="button" className="chip ms-auto" onClick={() => setEditing(true)}>{t("change")}</button>
        </div>
      ) : !challenge ? (
        <form onSubmit={send} className="mt-4 flex flex-wrap gap-2">
          <input className="field min-w-[220px] flex-1" dir="ltr" required value={dest} onChange={(e) => setDest(e.target.value)}
                 type={kind === "email" ? "email" : "tel"} inputMode={kind === "email" ? "email" : "tel"}
                 autoComplete={kind === "email" ? "email" : "tel"} placeholder={kind === "email" ? "name@example.com" : "069 123 4567"} />
          <button className="btn-primary" disabled={busy}>{busy ? <Loader2 size={16} className="animate-spin" /> : t("sendCode")}</button>
        </form>
      ) : (
        <form onSubmit={confirm} className="mt-4 space-y-2">
          <p className="text-sm text-ink-soft">{t(kind === "phone" ? "sentWhatsapp" : "sentEmail", { dest })}</p>
          <div className="flex flex-wrap gap-2">
            <input className="field w-40 text-center text-lg tracking-[0.4em] tabular" dir="ltr" inputMode="numeric" autoComplete="one-time-code"
                   pattern="\d{6}" maxLength={6} required value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} autoFocus aria-label={t("code")} />
            <button className="btn-primary" disabled={busy || code.length !== 6}>{t("confirm")}</button>
            <button type="button" className="btn-ghost" onClick={() => setChallenge(null)}>{t("back")}</button>
          </div>
        </form>
      )}
      {error && <p className="mt-2 text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}
