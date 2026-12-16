"use client";

import { CheckCircle2 } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";

export default function UnsubscribePage() {
  return (
    <Suspense fallback={<div className="container-page py-16"><div className="skeleton h-40" /></div>}>
      <Unsubscribe />
    </Suspense>
  );
}

/** Where the link at the foot of an email lands: no sign-in, that kind of email stops at once. */
function Unsubscribe() {
  const t = useTranslations("emailPrefs");
  const token = useSearchParams().get("t");
  const [state, setState] = useState<"working" | "kind" | "all" | "failed">(token ? "working" : "failed");
  const [kind, setKind] = useState<string | null>(null);
  const sent = useRef(false);

  async function post(everything: boolean) {
    setState("working");
    try {
      const r = await api<{ kind: string }>("/v1/email/unsubscribe", { method: "POST", body: { token, everything } });
      setKind(r.kind);
      setState(everything || r.kind === "*" ? "all" : "kind");
    } catch {
      setState("failed");
    }
  }

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    void post(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token]);

  return (
    <div className="container-page flex justify-center py-12">
      <div className="card w-full max-w-md space-y-4 p-7 text-center sm:p-8">
        {state === "working" && <div className="skeleton mx-auto h-24" />}
        {(state === "kind" || state === "all") && (
          <>
            <CheckCircle2 size={40} className="mx-auto text-trust" />
            <h1 className="text-[24px] font-bold">{state === "all" ? t("offAll") : t("offKind")}</h1>
            {state === "kind" && kind && t.has(`kinds.${kind}`) && <p className="text-ink-soft">{t(`kinds.${kind}`)}</p>}
            <p className="text-sm text-ink-soft">{t("alwaysSent")}</p>
            {state === "kind" && (
              <button type="button" className="btn-outline w-full" onClick={() => void post(true)}>{t("stopAll")}</button>
            )}
            <Link href="/account/notifications" className="btn-ghost w-full">{t("manage")}</Link>
          </>
        )}
        {state === "failed" && (
          <>
            <h1 className="text-[24px] font-bold">{t("badLink")}</h1>
            <p className="text-ink-soft">{t("badLinkBody")}</p>
            <Link href="/account/notifications" className="btn-primary w-full">{t("manage")}</Link>
          </>
        )}
      </div>
    </div>
  );
}
