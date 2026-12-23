"use client";

import { useQuery } from "@tanstack/react-query";
import { Building2, CheckCircle2, Loader2, MailCheck } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useRef, useState } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { mediaUrl } from "@/lib/media";
import { useWorkspace } from "@/lib/workspace";

interface Preview {
  company: string; account_id: string; handle: string | null; logo: string | null; role: string; title: string | null;
  work_email: string; state: "open" | "expired" | "revoked" | "accepted"; expires_at: string | null;
}

/** A colleague opens the link from their work inbox, signs in to their own account, and joins the business's team. */
export default function JoinTeamRoute() {
  return <Suspense fallback={<div className="skeleton mx-auto h-80 max-w-lg" />}><JoinTeam /></Suspense>;
}

function JoinTeam() {
  const t = useTranslations("joinTeam");
  const tb = useTranslations("business");
  const sp = useSearchParams();
  const token = sp.get("t") ?? "";
  // Back from signing in or creating an account (go=1): accept straight away, which is what they came to do.
  const autoAccept = sp.get("go") === "1";
  const tried = useRef(false);
  const { session, ready } = useAuth();
  const ws = useWorkspace();
  const router = useRouter();
  const look = useQuery({
    queryKey: ["team-invite", token],
    queryFn: () => api<Preview>("/v1/team-invites/preview", { method: "POST", body: { token } }),
    enabled: token.length >= 20, retry: false,
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [joined, setJoined] = useState<{ account_id: string; company: string } | null>(null);
  const inv = look.data;
  const company = inv?.company ?? "";

  async function accept() {
    setBusy(true);
    setError(null);
    try {
      const out = await api<{ account_id: string; company: string }>("/v1/team-invites/accept", { method: "POST", body: { token } });
      await ws.refresh();
      setJoined(out);
    } catch (e) {
      const c = e instanceof ApiError ? e.problem.code : "";
      setError(c === "already_member" ? t("already") : c === "work_email_taken" ? t("taken")
        : c === "invite_expired" ? t("expired", { company }) : c === "invite_revoked" ? t("revoked")
          : c === "invite_accepted" ? t("accepted") : e instanceof ApiError ? e.problem.title : t("invalid"));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (autoAccept && !tried.current && session && inv?.state === "open" && !joined) {
      tried.current = true;
      void accept();
    }
  }, [autoAccept, session, inv?.state, joined]); // eslint-disable-line react-hooks/exhaustive-deps

  if (token.length < 20 || look.isError) {
    return <Shell><p className="text-center text-ink-soft">{t("invalid")}</p></Shell>;
  }
  if (!inv) return <div className="skeleton mx-auto mt-10 h-80 max-w-lg" />;

  const closed = inv.state !== "open" && !joined;
  return (
    <Shell>
      <div className="flex flex-col items-center gap-3 text-center">
        <span className="flex h-16 w-16 items-center justify-center overflow-hidden rounded-2xl bg-cobalt-tint text-cobalt">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {inv.logo ? <img src={mediaUrl(inv.logo) ?? ""} alt="" className="h-full w-full object-cover" /> : <Building2 size={28} />}
        </span>
        <h1 className="text-[24px] font-bold leading-tight">{t("title", { company })}</h1>
        <p className="text-ink-soft">{t("asRole", { role: tb(`roles.${inv.role}`) })}{inv.title ? ` · ${inv.title}` : ""}</p>
        <p className="flex items-center gap-1.5 rounded-full bg-canvas px-3 py-1 text-sm"><MailCheck size={15} className="text-cobalt" />
          <span>{t("forEmail")}</span><b dir="ltr">{inv.work_email}</b></p>
      </div>

      {joined ? (
        <div className="space-y-3 text-center">
          <p className="flex items-center justify-center gap-2 font-semibold text-trust"><CheckCircle2 size={20} /> {t("joined", { company: joined.company })}</p>
          <button type="button" className="btn-primary w-full" onClick={() => { ws.switchToBusiness(joined.account_id); router.push("/account"); }}>
            {t("goBusiness", { company: joined.company })}
          </button>
        </div>
      ) : closed ? (
        <p className="rounded-lg bg-danger-tint p-3 text-center text-sm text-danger" role="alert">
          {inv.state === "expired" ? t("expired", { company }) : inv.state === "revoked" ? t("revoked") : t("accepted")}
        </p>
      ) : !ready ? (
        <div className="skeleton h-12" />
      ) : session ? (
        <button type="button" className="btn-primary w-full" disabled={busy} onClick={() => void accept()}>
          {busy && <Loader2 size={18} className="animate-spin" />} {t("accept")}
        </button>
      ) : (
        <div className="space-y-2">
          <Link href={{ pathname: "/login", query: { tab: "register", email: inv.work_email, next: `/join/team?t=${token}&go=1` } }}
                className="btn-primary w-full">{t("createAccount")}</Link>
          <Link href={{ pathname: "/login", query: { email: inv.work_email, next: `/join/team?t=${token}&go=1` } }}
                className="btn-ghost w-full">{t("signInInstead")}</Link>
          <p className="text-center text-sm text-ink-soft">{t("thenJoin", { company })}</p>
        </div>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}
      {!joined && !closed && <p className="text-center text-xs text-ink-faint">{t("note")}</p>}
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto mt-10 max-w-lg"><div className="card space-y-5 p-7">{children}</div></div>;
}
