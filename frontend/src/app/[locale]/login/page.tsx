"use client";

import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { SocialSignIn } from "@/components/account/SocialSignIn";
import { Segmented } from "@/components/motion/Segmented";
import type { Session } from "@/lib/types";

export default function LoginPage() {
  return (
    <Suspense>
      <Login />
    </Suspense>
  );
}

type Mode = "phone" | "email" | "register";

function Login() {
  const t = useTranslations("auth");
  const te = useTranslations("errors");
  const { signIn } = useAuth();
  const router = useRouter();
  const params = useSearchParams();
  const next = params.get("next");
  const oauthError = params.get("oauth_error");
  const [mode, setMode] = useState<Mode>("phone");
  // Sign-in by WhatsApp code shows only when the API can actually send WhatsApp messages.
  const channels = useQuery({
    queryKey: ["oauth-providers"],
    queryFn: () => api<{ providers: unknown[]; otp_channels?: string[] }>("/v1/auth/oauth/providers"),
    staleTime: 5 * 60_000,
  });
  const whatsappOn = channels.data ? (channels.data.otp_channels ?? ["whatsapp"]).includes("whatsapp") : true;
  useEffect(() => {
    if (!whatsappOn && mode === "phone") setMode("email");
  }, [whatsappOn, mode]);
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [mfaToken, setMfaToken] = useState<string | null>(null);
  const done = (s: Session | { mfa_required: true; mfa_token: string }) => {
    if ("mfa_required" in s) {
      setMfaToken(s.mfa_token);
      setCode("");
      return;
    }
    signIn(s);
    // Only same-site relative paths: never redirect to an attacker-controlled URL.
    router.replace(next && next.startsWith("/") && !next.startsWith("//") ? next : "/");
  };

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (e instanceof ApiError && e.problem.code === "whatsapp_unavailable") {
        setMode("email"); setChallenge(null);
        setError(t("whatsappUnavailable"));
      } else if (e instanceof ApiError && e.problem.code === "code_not_sent") {
        setError(t("codeNotSent"));
      } else setError(e instanceof ApiError ? e.problem.title : te("generic"));
    } finally {
      setBusy(false);
    }
  }

  const submit = (e: FormEvent) => {
    e.preventDefault();
    void run(async () => {
      if (mfaToken) {
        done(await api<Session>("/v1/auth/mfa", { method: "POST", body: { mfa_token: mfaToken, code } }));
      } else if (mode === "email") {
        done(await api<Session | { mfa_required: true; mfa_token: string }>("/v1/auth/login", { method: "POST", body: { email, password } }));
      } else if (mode === "register") {
        done(await api<Session>("/v1/auth/register", { method: "POST", body: { email, password, display_name: name } }));
      } else if (!challenge) {
        const r = await api<{ challenge_id: string }>("/v1/auth/otp/request", {
          method: "POST", body: { channel: "whatsapp", destination: phone, purpose: "login" },
        });
        setChallenge(r.challenge_id);
      } else {
        done(await api<Session | { mfa_required: true; mfa_token: string }>("/v1/auth/otp/verify", {
          method: "POST", body: { challenge_id: challenge, code, display_name: name || undefined },
        }));
      }
    });
  };

  return (
    <div className="container-page flex justify-center py-12">
      <form onSubmit={submit} className="card w-full max-w-md space-y-4 p-7 sm:p-8">
        <h1 className="text-[28px] font-bold">{mfaToken ? t("mfaTitle") : t("title")}</h1>
        {mfaToken ? (
          <div>
            <label className="label" htmlFor="mfa">{t("mfaCode")}</label>
            <input id="mfa" className="field text-center text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                   maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus dir="ltr" />
            <p className="hint">{t("mfaHint")}</p>
          </div>
        ) : (<>
        {oauthError && (
          <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">
            {t.has(`oauthError.${oauthError}`) ? t(`oauthError.${oauthError}`) : t("oauthError.failed")}
          </p>
        )}
        <SocialSignIn next={next} />
        {whatsappOn && (
          <Segmented value={mode === "register" ? "email" : mode} onChange={(m) => { setMode(m); setChallenge(null); }}
                     options={[{ value: "phone", label: t("withPhone") }, { value: "email", label: t("withEmail") }] as const} />
        )}

        {mode === "phone" && (
          <>
            <div>
              <label className="label" htmlFor="phone">{t("phone")}</label>
              <input id="phone" className="field" type="tel" autoComplete="tel" placeholder="069 123 4567" value={phone}
                     onChange={(e) => setPhone(e.target.value)} disabled={Boolean(challenge)} required />
            </div>
            {challenge && (
              <>
                <p className="text-sm text-ink-soft">{t("codeSentWhatsapp", { dest: phone })}</p>
                <div>
                  <label className="label" htmlFor="code">{t("code")}</label>
                  <input id="code" className="field tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                         pattern="\d{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
                </div>
                <div>
                  <label className="label" htmlFor="name">{t("name")}</label>
                  <input id="name" className="field" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
                </div>
              </>
            )}
          </>
        )}

        {(mode === "email" || mode === "register") && (
          <>
            {mode === "register" && (
              <div>
                <label className="label" htmlFor="rname">{t("name")}</label>
                <input id="rname" className="field" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} />
              </div>
            )}
            <div>
              <label className="label" htmlFor="email">{t("email")}</label>
              <input id="email" className="field" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
            </div>
            <div>
              <label className="label" htmlFor="pw">{t("password")}</label>
              <input id="pw" className="field" type="password" autoComplete={mode === "register" ? "new-password" : "current-password"}
                     minLength={mode === "register" ? 10 : 1} value={password} onChange={(e) => setPassword(e.target.value)} required />
              {mode === "email" && (
                <Link href={{ pathname: "/login/reset", query: { ...(email ? { email } : {}), ...(next ? { next } : {}) } }}
                      className="mt-1.5 inline-block text-sm font-semibold text-cobalt">
                  {t("forgotPassword")}
                </Link>
              )}
            </div>
          </>
        )}

        </>)}
        {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
        <button type="submit" disabled={busy} className="btn-primary w-full">
          {mfaToken ? t("verify") : mode === "phone" ? (challenge ? t("verify") : t("sendWhatsapp")) : mode === "register" ? t("register") : t("verify")}
        </button>
        {mode === "phone" && !mfaToken && <p className="text-center text-sm text-ink-soft">{t("whatsappNote")}</p>}
        {!mfaToken && (
          <p className="text-center text-xs text-ink-faint">
            {t.rich("consent", {
              terms: (c) => <Link href="/legal/terms" className="underline hover:text-ink">{c}</Link>,
              privacy: (c) => <Link href="/legal/privacy" className="underline hover:text-ink">{c}</Link>,
            })}
          </p>
        )}
        {mode !== "phone" && !mfaToken && (
          <p className="text-center text-sm text-ink-soft">
            {mode === "email" ? t("noAccount") : t("haveAccount")}{" "}
            <button type="button" className="font-semibold text-cobalt" onClick={() => setMode(mode === "email" ? "register" : "email")}>
              {mode === "email" ? t("register") : t("verify")}
            </button>
          </p>
        )}
      </form>
    </div>
  );
}
