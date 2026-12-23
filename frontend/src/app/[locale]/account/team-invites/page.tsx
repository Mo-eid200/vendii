"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, CheckCircle2, Loader2, UserPlus } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { mediaUrl } from "@/lib/media";
import { useWorkspace } from "@/lib/workspace";

interface Invite {
  id: string; role: string; title: string | null; expires_at: string | null; account_id: string; company: string;
  logo: string | null; invited_by_name: string; work_email: string;
}

/** Invitations to join a company's team, sent to the work address this account has proved. Accept here, no link. */
export default function MyTeamInvitesPage() {
  const t = useTranslations("myInvites");
  const tj = useTranslations("joinTeam");
  const tb = useTranslations("business");
  const f = useFormatter();
  const qc = useQueryClient();
  const ws = useWorkspace();
  const router = useRouter();
  const q = useQuery({ queryKey: ["my-team-invites"], queryFn: () => api<{ items: Invite[] }>("/v1/me/team-invites") });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [joined, setJoined] = useState<{ account_id: string; company: string } | null>(null);

  async function accept(inv: Invite) {
    setBusy(inv.id);
    setError(null);
    try {
      const out = await api<{ account_id: string; company: string }>(`/v1/me/team-invites/${inv.id}/accept`, { method: "POST" });
      await ws.refresh();
      await qc.invalidateQueries({ queryKey: ["my-team-invites"] });
      setJoined(out);
    } catch (e) {
      const c = e instanceof ApiError ? e.problem.code : "";
      setError(c === "already_member" ? tj("already") : c === "work_email_taken" ? tj("taken")
        : c === "invite_expired" ? tj("expired", { company: inv.company }) : c === "invite_revoked" ? tj("revoked")
          : e instanceof ApiError ? e.problem.title : tj("invalid"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="mx-auto max-w-2xl space-y-5">
      <header>
        <h1 className="flex items-center gap-2 text-[26px] font-bold"><UserPlus size={24} /> {t("title")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("subtitle")}</p>
      </header>

      {joined && (
        <div className="card flex flex-wrap items-center gap-3 p-4">
          <CheckCircle2 size={20} className="text-trust" />
          <p className="me-auto font-semibold">{tj("joined", { company: joined.company })}</p>
          <button type="button" className="btn-primary" onClick={() => { ws.switchToBusiness(joined.account_id); router.push("/account"); }}>
            {tj("goBusiness", { company: joined.company })}
          </button>
        </div>
      )}
      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}

      {q.isLoading && <div className="skeleton h-32" />}
      {q.data?.items.length === 0 && !joined && <p className="card p-8 text-center text-ink-soft">{t("empty")}</p>}
      <ul className="space-y-3">
        {q.data?.items.map((inv) => (
          <li key={inv.id} className="card flex flex-wrap items-center gap-4 p-4">
            <span className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-2xl bg-cobalt-tint text-cobalt">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              {inv.logo ? <img src={mediaUrl(inv.logo) ?? ""} alt="" className="h-full w-full object-cover" /> : <Building2 size={24} />}
            </span>
            <div className="min-w-0 flex-1">
              <p className="text-lg font-bold">{inv.company}</p>
              <p className="text-sm text-ink-soft">
                {tj("asRole", { role: tb(`roles.${inv.role}`) })}{inv.title ? ` · ${inv.title}` : ""}
                {inv.invited_by_name ? ` · ${t("by", { who: inv.invited_by_name })}` : ""}
              </p>
              <p className="text-xs text-ink-faint">
                <span dir="ltr">{inv.work_email}</span>
                {inv.expires_at ? ` · ${t("expires", { when: f.relativeTime(new Date(inv.expires_at)) })}` : ""}
              </p>
            </div>
            <button type="button" className="btn-primary" disabled={busy !== null} onClick={() => void accept(inv)}>
              {busy === inv.id && <Loader2 size={16} className="animate-spin" />} {tj("accept")}
            </button>
          </li>
        ))}
      </ul>
      <p className="text-xs text-ink-faint">{tj("note")}</p>
    </div>
  );
}
