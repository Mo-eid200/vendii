"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, Loader2, UserRound, type LucideIcon } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useState, type FormEvent } from "react";
import { SocialSignIn } from "@/components/account/SocialSignIn";
import { Segmented } from "@/components/motion/Segmented";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { Session } from "@/lib/types";

export type AuthTab = "signin" | "register";
export type AccountType = "individual" | "business";
type Method = "phone" | "email";
type MaybeMfa = Session | { mfa_required: true; mfa_token: string };

/**
 * Sign in or create an account, in one place. Signing in works by WhatsApp code (when the API can send one) or by
 * email and password. A new account starts as a person or as a company. A company is made with the account itself
 * (the person's name and the company's name), so the dashboard opens in the company's own menu from the first
 * screen; its logo and details follow on the company page. Someone joining a company's team from an invitation signs
 * up as a person: the invitation adds them to that company.
 */
export function AuthForm({ next, initialTab = "signin", initialType = "individual", initialEmail, oauthError, onDone, onReset }: {
  next?: string | null; initialTab?: AuthTab; initialType?: AccountType; oauthError?: string | null;
  /** Opens on email with this address filled in (an invitation sent to a work address). */
  initialEmail?: string | null;
  onDone(session: Session, type: AccountType | null): void;
  /** Called when the person follows "Forgot your password?", so a panel can close first. */
  onReset?(): void;
}) {
  const t = useTranslations("auth");
  const te = useTranslations("errors");
  const [tab, setTab] = useState<AuthTab>(initialTab);
  const [method, setMethod] = useState<Method>(initialEmail ? "email" : "phone");
  // An invitation to a company's team adds the person to that company, so they don't open a company of their own.
  const joining = Boolean(next?.startsWith("/join/team"));
  const [type, setType] = useState<AccountType>(joining ? "individual" : initialType);
  const business = type === "business";
  // Sign-in by WhatsApp code shows only when the API can actually send WhatsApp messages.
  const channels = useQuery({
    queryKey: ["oauth-providers"],
    queryFn: () => api<{ providers: unknown[]; otp_channels?: string[] }>("/v1/auth/oauth/providers"),
    staleTime: 5 * 60_000,
  });
  const whatsappOn = channels.data ? (channels.data.otp_channels ?? ["whatsapp"]).includes("whatsapp") : true;
  useEffect(() => {
    if (!whatsappOn && method === "phone") setMethod("email");
  }, [whatsappOn, method]);
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState(initialEmail ?? "");
  const [password, setPassword] = useState("");
  const [name, setName] = useState("");
  const [company, setCompany] = useState("");
  const [challenge, setChallenge] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [mfaToken, setMfaToken] = useState<string | null>(null);

  const register = tab === "register";
  const finish = (s: MaybeMfa) => {
    if ("mfa_required" in s) {
      setMfaToken(s.mfa_token);
      setCode("");
      return;
    }
    onDone(s, register ? type : null);
  };

  function switchTab(next: AuthTab) {
    setTab(next);
    setChallenge(null);
    setError(null);
  }

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      if (e instanceof ApiError && e.problem.code === "whatsapp_unavailable") {
        setMethod("email"); setChallenge(null);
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
        finish(await api<Session>("/v1/auth/mfa", { method: "POST", body: { mfa_token: mfaToken, code } }));
      } else if (register) {
        finish(await api<Session>("/v1/auth/register", {
          method: "POST",
          body: business
            ? { email, password, display_name: name, account_type: "business", company_name: company }
            : { email, password, display_name: name, account_type: "individual" },
        }));
      } else if (method === "email") {
        finish(await api<MaybeMfa>("/v1/auth/login", { method: "POST", body: { email, password } }));
      } else if (!challenge) {
        const r = await api<{ challenge_id: string }>("/v1/auth/otp/request", {
          method: "POST", body: { channel: "whatsapp", destination: phone, purpose: "login" },
        });
        setChallenge(r.challenge_id);
      } else {
        finish(await api<MaybeMfa>("/v1/auth/otp/verify", {
          method: "POST", body: { challenge_id: challenge, code, display_name: name || undefined },
        }));
      }
    });
  };

  if (mfaToken) {
    return (
      <form onSubmit={submit} className="space-y-4">
        <h2 className="text-[26px] font-bold">{t("mfaTitle")}</h2>
        <div>
          <label className="label" htmlFor="mfa">{t("mfaCode")}</label>
          <input id="mfa" className="field text-center text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                 maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus dir="ltr" />
          <p className="hint">{t("mfaHint")}</p>
        </div>
        {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
        <button type="submit" disabled={busy} className="btn-primary w-full">
          {busy && <Loader2 size={18} className="animate-spin" />} {t("verify")}
        </button>
      </form>
    );
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      <div className="space-y-1.5">
        <h2 className="text-[26px] font-bold leading-tight">{register ? t("panel.registerTitle") : t("panel.signinTitle")}</h2>
        <p className="text-sm text-ink-soft">{register ? (joining ? t("panel.joiningIntro") : t("panel.registerIntro")) : t("panel.signinIntro")}</p>
      </div>

      <Segmented value={tab} onChange={switchTab} label={t("panel.tabs")}
                 options={[{ value: "signin", label: t("panel.signin") }, { value: "register", label: t("panel.register") }] as const} />

      {oauthError && (
        <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">
          {t.has(`oauthError.${oauthError}`) ? t(`oauthError.${oauthError}`) : t("oauthError.failed")}
        </p>
      )}

      {register ? (
        <>
          {!joining && (
            <fieldset>
              <legend className="label">{t("panel.typeLabel")}</legend>
              <div role="radiogroup" aria-label={t("panel.typeLabel")} className="grid grid-cols-2 gap-2.5">
                <TypeCard on={!business} onPick={() => setType("individual")} icon={UserRound}
                          title={t("panel.individual")} body={t("panel.individualBody")} />
                <TypeCard on={business} onPick={() => setType("business")} icon={Building2}
                          title={t("panel.business")} body={t("panel.businessBody")} />
              </div>
            </fieldset>
          )}
          {business && (
            <div>
              <label className="label" htmlFor="rcompany">{t("panel.companyName")}</label>
              <input id="rcompany" className="field" autoComplete="organization" value={company}
                     onChange={(e) => setCompany(e.target.value)} required minLength={2} maxLength={200} />
              <p className="hint">{t("panel.businessNext")}</p>
            </div>
          )}
          <div>
            <label className="label" htmlFor="rname">{business ? t("panel.yourName") : t("name")}</label>
            <input id="rname" className="field" autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} />
            {business && <p className="hint">{t("panel.yourNameHint")}</p>}
          </div>
          <div>
            <label className="label" htmlFor="remail">{business ? t("panel.workEmail") : t("email")}</label>
            <input id="remail" className="field" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
          </div>
          <div>
            <label className="label" htmlFor="rpw">{t("password")}</label>
            <input id="rpw" className="field" type="password" autoComplete="new-password" minLength={10} value={password}
                   onChange={(e) => setPassword(e.target.value)} required />
            <p className="hint">{t("reset.passwordHint")}</p>
          </div>
        </>
      ) : (
        <>
          <SocialSignIn next={next} />
          {whatsappOn && (
            <Segmented value={method} onChange={(m) => { setMethod(m); setChallenge(null); }} size="sm"
                       options={[{ value: "phone", label: t("withPhone") }, { value: "email", label: t("withEmail") }] as const} />
          )}
          {method === "phone" ? (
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
          ) : (
            <>
              <div>
                <label className="label" htmlFor="email">{t("email")}</label>
                <input id="email" className="field" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <div>
                <label className="label" htmlFor="pw">{t("password")}</label>
                <input id="pw" className="field" type="password" autoComplete="current-password" value={password}
                       onChange={(e) => setPassword(e.target.value)} required />
                <Link href={{ pathname: "/login/reset", query: { ...(email ? { email } : {}), ...(next ? { next } : {}) } }}
                      onClick={onReset} className="mt-1.5 inline-block text-sm font-semibold text-cobalt">
                  {t("forgotPassword")}
                </Link>
              </div>
            </>
          )}
        </>
      )}

      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      <button type="submit" disabled={busy} className="btn-primary w-full">
        {busy && <Loader2 size={18} className="animate-spin" />}
        {register ? (business ? t("panel.registerBusiness") : t("register")) : method === "phone" ? (challenge ? t("verify") : t("sendWhatsapp")) : t("verify")}
      </button>
      {!register && method === "phone" && <p className="text-center text-sm text-ink-soft">{t("whatsappNote")}</p>}
      <p className="text-center text-xs text-ink-faint">
        {t.rich("consent", {
          terms: (c) => <Link href="/legal/terms" className="underline hover:text-ink">{c}</Link>,
          privacy: (c) => <Link href="/legal/privacy" className="underline hover:text-ink">{c}</Link>,
        })}
      </p>
      <p className="text-center text-sm text-ink-soft">
        {register ? t("haveAccount") : t("noAccount")}{" "}
        <button type="button" className="font-semibold text-cobalt" onClick={() => switchTab(register ? "signin" : "register")}>
          {register ? t("panel.signin") : t("register")}
        </button>
      </p>
    </form>
  );
}

function TypeCard({ on, onPick, icon: Icon, title, body }: {
  on: boolean; onPick(): void; icon: LucideIcon; title: string; body: string;
}) {
  return (
    <button type="button" role="radio" aria-checked={on} onClick={onPick}
            className={`flex flex-col items-start gap-1 rounded-[var(--radius-control)] border p-3 text-start transition-colors ${on ? "border-cobalt bg-cobalt-tint" : "border-line hover:border-line-strong"}`}>
      <Icon size={18} className={on ? "text-cobalt" : "text-ink-soft"} />
      <span className="text-sm font-semibold">{title}</span>
      <span className="text-[12.5px] leading-snug text-ink-soft">{body}</span>
    </button>
  );
}
