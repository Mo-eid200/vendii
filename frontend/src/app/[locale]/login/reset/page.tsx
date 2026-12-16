"use client";

import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Session } from "@/lib/types";

export default function ResetPasswordPage() {
  return (
    <Suspense>
      <Reset />
    </Suspense>
  );
}

type Result = Session | { mfa_required: true; mfa_token: string };

/**
 * Forgot password: a 6-digit code goes to the account's email, the code and a new password sign the person in.
 * The same flow proves the email, so anything someone else set up on an unproven sign-up is cleared on the server.
 */
function Reset() {
  const t = useTranslations("auth");
  const te = useTranslations("errors");
  const { signIn } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next");
  const [email, setEmail] = useState(params.get("email") ?? "");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [resent, setResent] = useState(false);

  function finish(s: Result) {
    if ("mfa_required" in s) {
      setMfaToken(s.mfa_token);
      setCode("");
      return;
    }
    signIn(s);
    // Only same-site relative paths: never redirect to an attacker-controlled URL.
    router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
  }

  function explain(e: unknown): string {
    if (!(e instanceof ApiError)) return te("generic");
    switch (e.problem.code) {
      case "no_account": return t("reset.noAccount");
      case "code_not_sent": return t("codeNotSent");
      case "account_suspended": return t("reset.suspended");
      default: return e.problem.title;
    }
  }

  async function send() {
    const r = await api<{ challenge_id: string }>("/v1/auth/otp/request", {
      method: "POST", body: { channel: "email", destination: email, purpose: "reset_password" },
    });
    setChallenge(r.challenge_id);
    setCode("");
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    void (async () => {
      try {
        if (mfaToken) finish(await api<Session>("/v1/auth/mfa", { method: "POST", body: { mfa_token: mfaToken, code } }));
        else if (!challenge) await send();
        else finish(await api<Result>("/v1/auth/otp/verify", { method: "POST", body: { challenge_id: challenge, code, new_password: password } }));
      } catch (err) {
        setError(explain(err));
      } finally {
        setBusy(false);
      }
    })();
  };

  async function resend() {
    setBusy(true); setError(null);
    try {
      await send();
      setResent(true);
    } catch (err) {
      setError(explain(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="container-page flex justify-center py-12">
      <form onSubmit={submit} className="card w-full max-w-md space-y-4 p-7 sm:p-8">
        <h1 className="text-[28px] font-bold">{mfaToken ? t("mfaTitle") : t("reset.title")}</h1>
        {mfaToken ? (
          <div>
            <label className="label" htmlFor="mfa">{t("mfaCode")}</label>
            <input id="mfa" className="field text-center text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                   maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus dir="ltr" />
            <p className="hint">{t("mfaHint")}</p>
          </div>
        ) : (
          <>
            {!challenge && <p className="text-sm text-ink-soft">{t("reset.intro")}</p>}
            <div>
              <label className="label" htmlFor="email">{t("email")}</label>
              <input id="email" className="field" type="email" autoComplete="email" value={email}
                     onChange={(e) => setEmail(e.target.value)} disabled={Boolean(challenge)} required dir="ltr" />
            </div>
            {challenge && (
              <>
                <p className="text-sm text-ink-soft">{t("reset.codeSent", { dest: email })}</p>
                <div>
                  <label className="label" htmlFor="code">{t("code")}</label>
                  <input id="code" className="field tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                         pattern="\d{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus dir="ltr" />
                </div>
                <div>
                  <label className="label" htmlFor="pw">{t("reset.newPassword")}</label>
                  <input id="pw" className="field" type="password" autoComplete="new-password" minLength={10} maxLength={200}
                         value={password} onChange={(e) => setPassword(e.target.value)} required />
                  <p className="hint">{t("reset.passwordHint")}</p>
                </div>
              </>
            )}
          </>
        )}
        {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
        <button type="submit" disabled={busy} className="btn-primary w-full">
          {mfaToken ? t("verify") : challenge ? t("reset.save") : t("reset.send")}
        </button>
        {challenge && !mfaToken && (
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <button type="button" className="font-semibold text-cobalt" disabled={busy} onClick={() => void resend()}>
              {resent ? t("reset.resent") : t("reset.resend")}
            </button>
            <button type="button" className="text-ink-soft" onClick={() => { setChallenge(null); setError(null); setResent(false); }}>
              {t("reset.otherEmail")}
            </button>
          </div>
        )}
        <p className="text-center text-sm text-ink-soft">
          <Link href={{ pathname: "/login", query: next ? { next } : {} }} className="font-semibold text-cobalt">{t("reset.back")}</Link>
        </p>
      </form>
    </div>
  );
}
