"use client";

import { BadgeCheck, Building2, MessageCircle, ShieldCheck } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useRef } from "react";
import { AuthForm } from "@/components/auth/AuthForm";
import { useRouter } from "@/i18n/routing";
import { useAuth } from "@/lib/auth";
import { safeNext, useFinishAuth } from "@/lib/authPanel";

export default function LoginPage() {
  return (
    <Suspense>
      <Login />
    </Suspense>
  );
}

/**
 * The sign-in page that links and sign-in redirects open: the same panel as the header's, on the left half of the
 * page, with what VENDII offers on the other half. ?tab=register opens on "Create account", and &type=business on a
 * company sign-up.
 */
function Login() {
  const t = useTranslations("auth");
  const params = useSearchParams();
  const router = useRouter();
  const { session, ready } = useAuth();
  const finish = useFinishAuth();
  const next = safeNext(params.get("next"));
  const signedInHere = useRef(false);

  // Already signed in (another tab, or the back button): go on to where this page was sending them. A sign-in made
  // on this page sends them on itself (a new business goes to its company details first).
  useEffect(() => {
    if (ready && session && !signedInHere.current) router.replace(next ?? "/");
  }, [ready, session, next, router]);

  return (
    <div className="grid min-h-[calc(100dvh-4rem)] lg:grid-cols-2">
      <section className="auth-panel flex items-center justify-center bg-surface px-6 py-10 shadow-[20px_0_60px_-40px_rgb(0_0_0/0.5)] sm:px-10">
        <div className="w-full max-w-md">
          <AuthForm next={next} initialTab={params.get("tab") === "register" ? "register" : "signin"}
                    initialType={params.get("type") === "business" ? "business" : "individual"}
                    initialEmail={/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(params.get("email") ?? "") ? params.get("email") : null}
                    oauthError={params.get("oauth_error")}
                    onDone={(s, type) => { signedInHere.current = true; finish(s, type, next, "/"); }} />
        </div>
      </section>
      <aside className="relative hidden overflow-hidden bg-cobalt lg:flex lg:items-center lg:justify-center">
        <div aria-hidden className="absolute -end-24 -top-24 h-96 w-96 rounded-full bg-white/10 blur-3xl" />
        <div aria-hidden className="absolute -bottom-32 -start-16 h-[28rem] w-[28rem] rounded-full bg-white/10 blur-3xl" />
        <div className="relative max-w-md space-y-6 px-10 text-on-cobalt">
          <h2 className="text-[34px] font-bold leading-tight">{t("panel.sideTitle")}</h2>
          <ul className="space-y-4 text-[15px]">
            {([["side1", ShieldCheck], ["side2", MessageCircle], ["side3", Building2], ["side4", BadgeCheck]] as const).map(([k, Icon]) => (
              <li key={k} className="flex items-start gap-3">
                <Icon size={20} className="mt-0.5 shrink-0 opacity-90" /> <span>{t(`panel.${k}`)}</span>
              </li>
            ))}
          </ul>
        </div>
      </aside>
    </div>
  );
}
