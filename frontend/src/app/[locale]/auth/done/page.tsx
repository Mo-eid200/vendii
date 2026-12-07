"use client";

import { Loader2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Session } from "@/lib/types";

/** Landing page after Google / Apple / Microsoft: the API already set the session cookie; finish here and move on. */
export default function AuthDonePage() {
  return (
    <Suspense>
      <Done />
    </Suspense>
  );
}

function safe(next: string | null): string {
  return next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
}

function Done() {
  const t = useTranslations("auth");
  const params = useSearchParams();
  const next = safe(params.get("next"));
  const mfaToken = params.get("mfa");
  const handoff = params.get("h");
  const { session, ready, signIn } = useAuth();
  const router = useRouter();
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [redeeming, setRedeeming] = useState(Boolean(handoff));
  const redeemed = useRef(false);

  // Social sign-in hands the session over with a one-time code; redeeming it on this origin sets a
  // first-party session cookie (see POST /v1/auth/handoff).
  useEffect(() => {
    if (!handoff || redeemed.current) return;
    redeemed.current = true;
    api<Session>("/v1/auth/handoff", { method: "POST", body: { code: handoff } })
      .then((s) => {
        signIn(s);
        router.replace(next);
      })
      .catch(() => setRedeeming(false));
  }, [handoff, next, router, signIn]);

  useEffect(() => {
    if (!mfaToken && !handoff && ready && session) router.replace(next);
  }, [mfaToken, handoff, ready, session, next, router]);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      signIn(await api<Session>("/v1/auth/mfa", { method: "POST", body: { mfa_token: mfaToken, code } }));
      router.replace(next);
    } catch (err) {
      setError(err instanceof ApiError ? err.problem.title : t("oauthError.failed"));
    }
  }

  if (mfaToken) {
    return (
      <div className="container-page flex justify-center py-12">
        <form onSubmit={submit} className="card w-full max-w-md space-y-4 p-7 sm:p-8">
          <h1 className="text-[28px] font-bold">{t("mfaTitle")}</h1>
          <label className="label" htmlFor="mfa">{t("mfaCode")}</label>
          <input id="mfa" className="field text-center text-lg tracking-[0.4em]" inputMode="numeric" autoComplete="one-time-code"
                 maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus dir="ltr" />
          {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
          <button type="submit" className="btn-primary w-full">{t("verify")}</button>
        </form>
      </div>
    );
  }
  return (
    <div className="container-page flex flex-col items-center gap-4 py-24 text-center">
      {ready && !session && !redeeming ? (
        <>
          <p className="text-lg font-semibold">{t("oauthError.failed")}</p>
          <Link href={{ pathname: "/login", query: { next } }} className="btn-primary">{t("tryAgain")}</Link>
        </>
      ) : (
        <>
          <Loader2 className="animate-spin text-cobalt" size={28} />
          <p className="text-ink-soft">{t("signingIn")}</p>
        </>
      )}
    </div>
  );
}
