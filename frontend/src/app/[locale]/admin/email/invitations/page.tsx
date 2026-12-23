"use client";

import { useQuery } from "@tanstack/react-query";
import { Search, UserPlus } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useDeferredValue, useState } from "react";
import { EmailTabs } from "@/components/admin/EmailTabs";
import { ProblemNote } from "@/components/billing/bits";
import { api } from "@/lib/api";

interface Row {
  id: string; work_email: string; role: string; title: string | null; sent_count: number; last_sent_at: string; expires_at: string | null;
  accepted_at: string | null; revoked_at: string | null; created_at: string; state: State; company: string | null;
  company_handle: string | null; invited_by: string | null; email_status: string | null; email_error: string | null;
}
type State = "waiting" | "expired" | "accepted" | "withdrawn";
interface View { items: Row[]; last_30_days: Record<State, number> }

const STATES: State[] = ["waiting", "accepted", "expired", "withdrawn"];
const STATE_TONE: Record<State, string> = {
  waiting: "bg-amber-100 text-amber-800", accepted: "bg-emerald-100 text-emerald-800", expired: "bg-ink/10 text-ink-soft", withdrawn: "bg-ink/10 text-ink-soft",
};
const MAIL_TONE: Record<string, string> = {
  sent: "bg-sky-100 text-sky-800", delivered: "bg-emerald-100 text-emerald-800", delayed: "bg-amber-100 text-amber-800",
  bounced: "bg-rose-100 text-rose-800", complained: "bg-rose-100 text-rose-800", failed: "bg-rose-100 text-rose-800", suppressed: "bg-ink/10 text-ink-soft",
};

/** Every company team invitation on VENDII: who was invited where, whether they joined, and how the email did. */
export default function EmailInvitationsPage() {
  const t = useTranslations("emailInvites");
  const tl = useTranslations("emailLog");
  const f = useFormatter();
  const [q, setQ] = useState("");
  const [state, setState] = useState<State | "">("");
  const dq = useDeferredValue(q.trim());
  const v = useQuery({
    queryKey: ["admin-invites", dq, state],
    queryFn: () => api<View>("/v1/admin/team-invitations", { query: { q: dq || undefined, state: state || undefined } }),
    refetchInterval: 60_000,
  });

  return (
    <div className="space-y-6">
      <header>
        <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><UserPlus size={22} /> {t("title")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("subtitle")}</p>
      </header>
      <EmailTabs />

      <div className="flex flex-wrap gap-2">
        {STATES.map((s) => (
          <button key={s} type="button" onClick={() => setState(state === s ? "" : s)}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold ${STATE_TONE[s]} ${state === s ? "ring-2 ring-cobalt" : ""}`}>
            {t(`state.${s}`)} · {v.data?.last_30_days[s] ?? 0}
          </button>
        ))}
        <span className="self-center text-xs text-ink-soft">{t("last30")}</span>
      </div>

      <label className="relative block">
        <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-ink-soft" />
        <input className="input w-full ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} />
      </label>

      <ProblemNote error={v.error} fallback={t("loadFailed")} />

      <section className="panel overflow-x-auto">
        {v.isLoading ? <div className="skeleton h-40" /> : null}
        {v.data && v.data.items.length === 0 ? <p className="p-8 text-center text-sm text-ink-soft">{t("empty")}</p> : null}
        {v.data && v.data.items.length > 0 ? (
          <table className="w-full min-w-[820px] text-sm">
            <thead>
              <tr className="border-b border-ink/10 text-xs uppercase tracking-wide text-ink-soft">
                <th className="px-4 py-2 text-start">{t("who")}</th>
                <th className="px-4 py-2 text-start">{t("company")}</th>
                <th className="px-4 py-2 text-start">{t("stateCol")}</th>
                <th className="px-4 py-2 text-start">{t("email")}</th>
                <th className="px-4 py-2 text-start">{t("when")}</th>
              </tr>
            </thead>
            <tbody>
              {v.data.items.map((r) => (
                <tr key={r.id} className="border-b border-ink/5 align-top">
                  <td className="px-4 py-2.5">
                    <p dir="ltr" className="text-start font-medium">{r.work_email}</p>
                    <p className="text-xs text-ink-soft">{t(`role.${r.role}`)}{r.title ? ` · ${r.title}` : ""}</p>
                  </td>
                  <td className="px-4 py-2.5">
                    <p className="font-medium">{r.company ?? "—"}</p>
                    {r.invited_by && <p className="text-xs text-ink-soft">{t("by", { who: r.invited_by })}</p>}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${STATE_TONE[r.state]}`}>{t(`state.${r.state}`)}</span>
                    {r.state === "waiting" && r.expires_at && (
                      <p className="mt-1 text-xs text-ink-soft">{t("expires", { when: f.relativeTime(new Date(r.expires_at)) })}</p>
                    )}
                  </td>
                  <td className="px-4 py-2.5">
                    {r.email_status
                      ? <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${MAIL_TONE[r.email_status] ?? ""}`}>{tl(`status.${r.email_status}`)}</span>
                      : <span className="text-xs text-ink-faint">—</span>}
                    <p className="mt-1 text-xs text-ink-soft">{t("sentTimes", { n: r.sent_count })}</p>
                    {r.email_error ? <p className="mt-0.5 line-clamp-2 text-xs text-rose-700">{r.email_error}</p> : null}
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink-soft">
                    {f.dateTime(new Date(r.accepted_at ?? r.last_sent_at), { dateStyle: "short", timeStyle: "short" })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>
    </div>
  );
}
