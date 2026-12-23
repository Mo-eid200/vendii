"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, Loader2, MailCheck, RotateCw, Send, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";

const ROLES = ["admin", "manager", "agent", "member"] as const;
type Role = (typeof ROLES)[number];

export interface TeamInvite {
  id: string; work_email: string; role: Role; title: string | null; sent_count: number; last_sent_at: string;
  expires_at: string | null; expired: boolean; invited_by_name: string; company_email?: boolean;
}

export function useTeamInvites(accountId: string | undefined, enabled = true) {
  return useQuery({
    queryKey: ["business-invites", accountId],
    queryFn: () => api<{ items: TeamInvite[] }>("/v1/business/invites"),
    enabled: Boolean(accountId) && enabled,
  });
}

/**
 * Adding a colleague, the professional way: an invitation to their work address on the company's domain. They
 * accept from their own VENDII account, which proves the address, and only then join the team.
 */
export function TeamInvites({ accountId }: { accountId: string }) {
  const t = useTranslations("business");
  const locale = useLocale();
  const qc = useQueryClient();
  const q = useTeamInvites(accountId);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<Role>("agent");
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<{ text: string; verify?: boolean } | null>(null);

  async function run(id: string, fn: () => Promise<{ items: TeamInvite[] }>, done?: string) {
    setBusy(id);
    setError(null);
    setNote(null);
    try {
      qc.setQueryData(["business-invites", accountId], await fn());
      if (done) setNote(done);
      return true;
    } catch (err) {
      const p = err instanceof ApiError ? err.problem : null;
      const domain = (p?.details as { company_domain?: string } | undefined)?.company_domain ?? "";
      setError(
        p?.code === "bad_email" ? { text: t("team.errEmail") }
          : p?.code === "free_mail_domain" ? { text: t("team.errFree") }
          : p?.code === "domain_mismatch" ? { text: t("team.errDomain", { domain }) }
            : p?.code === "company_domain_needed" ? { text: t("team.errNeedDomain"), verify: true }
              : p?.code === "already_member" ? { text: t("team.already") }
                : p?.code === "invite_limit" ? { text: t("team.errLimit") }
                  : { text: p?.title ?? t("errors.network") });
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function invite(e: FormEvent) {
    e.preventDefault();
    const to = email.trim().toLowerCase();
    const ok = await run("new", () => api("/v1/business/invites", { method: "POST", body: { email: to, role, title: title.trim() || null } }),
      t("team.sentTo", { email: to }));
    if (ok) { setEmail(""); setTitle(""); }
  }

  const items = q.data?.items ?? [];
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short" });

  return (
    <section className="card space-y-4 p-5">
      <div>
        <h2 className="font-bold">{t("team.inviteTitle")}</h2>
        <p className="text-sm text-ink-soft">{t("team.inviteIntro")}</p>
      </div>
      <form onSubmit={invite} className="grid gap-3 sm:grid-cols-[1fr_12rem] sm:items-end">
        <label className="block">
          <span className="label">{t("team.workEmail")}</span>
          <input className="field" type="email" dir="ltr" required autoComplete="off" value={email}
                 onChange={(e) => setEmail(e.target.value)} placeholder="name@example.com" />
        </label>
        <label className="block">
          <span className="label">{t("team.role")}</span>
          <select className="field" value={role} onChange={(e) => setRole(e.target.value as Role)}>
            {ROLES.map((r) => <option key={r} value={r}>{t(`roles.${r}`)}</option>)}
          </select>
        </label>
        <label className="block">
          <span className="label">{t("team.titleOptional")}</span>
          <input className="field" maxLength={80} value={title} onChange={(e) => setTitle(e.target.value)} placeholder={t("team.jobTitlePlaceholder")} />
        </label>
        <button type="submit" className="btn-primary whitespace-nowrap" disabled={busy !== null || !email.includes("@")}>
          {busy === "new" ? <Loader2 size={18} className="animate-spin" /> : <Send size={17} />} {t("team.invite")}
        </button>
      </form>
      {note && <p className="flex items-center gap-2 rounded-lg bg-trust/10 p-3 text-sm text-trust" role="status"><MailCheck size={17} /> {note}</p>}
      {error && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">
          <span className="me-auto">{error.text}</span>
          {error.verify && <Link href="/account/business" className="btn-outline h-9 text-sm">{t("team.verifyCompany")}</Link>}
        </div>
      )}

      {items.length > 0 && (
        <div className="space-y-2">
          <h3 className="text-sm font-semibold text-ink-soft">{t("team.pending")}</h3>
          <ul className="divide-y divide-line rounded-xl border border-line">
            {items.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 px-4 py-3 text-sm">
                <div className="me-auto min-w-0">
                  <p className="flex items-center gap-1.5 font-semibold">
                    <span className="truncate" dir="ltr">{i.work_email}</span>
                    {i.company_email && <BadgeCheck size={15} className="shrink-0 text-trust" aria-label={t("team.companyEmail")} />}
                  </p>
                  <p className="text-ink-soft">
                    {t(`roles.${i.role}`)}{i.title ? ` · ${i.title}` : ""} · {t("team.sentTimes", { count: i.sent_count })} ·{" "}
                    {i.expired ? <span className="font-semibold text-danger">{t("team.expired")}</span>
                      : i.expires_at ? t("team.expiresOn", { date: date(i.expires_at) }) : t("team.waitingOpen")}
                  </p>
                </div>
                <button type="button" className="btn-ghost h-9 text-sm" disabled={busy !== null}
                        onClick={() => void run(i.id, () => api(`/v1/business/invites/${i.id}/resend`, { method: "POST" }), t("team.sentTo", { email: i.work_email }))}>
                  {busy === i.id ? <Loader2 size={15} className="animate-spin" /> : <RotateCw size={15} />} {t("team.resend")}
                </button>
                <button type="button" className="btn-ghost h-9 text-sm text-danger" disabled={busy !== null}
                        onClick={() => window.confirm(t("team.withdrawConfirm", { email: i.work_email }))
                          && void run(i.id, () => api(`/v1/business/invites/${i.id}`, { method: "DELETE" }))}>
                  <X size={15} /> {t("team.withdraw")}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
