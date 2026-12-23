"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Mail, MailX, RotateCcw, Search } from "lucide-react";
import { useFormatter, useTranslations } from "next-intl";
import { useDeferredValue, useState } from "react";
import { EmailTabs } from "@/components/admin/EmailTabs";
import { ProblemNote } from "@/components/billing/bits";
import { api } from "@/lib/api";

interface Row { id: string; to_email: string; subject: string; kind: string | null; status: string; error: string | null; created_at: string; updated_at: string }
interface Supp { email: string; reason: string; detail: string | null; created_at: string }
interface View { items: Row[]; last_7_days: Record<string, number>; suppressed: Supp[] }

const STATUSES = ["sent", "delivered", "delayed", "bounced", "complained", "failed", "suppressed"] as const;
const TONE: Record<string, string> = {
  sent: "bg-sky-100 text-sky-800", delivered: "bg-emerald-100 text-emerald-800", delayed: "bg-amber-100 text-amber-800",
  bounced: "bg-rose-100 text-rose-800", complained: "bg-rose-100 text-rose-800", failed: "bg-rose-100 text-rose-800",
  suppressed: "bg-ink/10 text-ink-soft",
};

/** What the platform emailed and what became of it, plus the addresses we stopped writing to. */
export default function AdminEmailPage() {
  const t = useTranslations("emailLog");
  const f = useFormatter();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const dq = useDeferredValue(q.trim());
  const v = useQuery({
    queryKey: ["admin-email", dq, status],
    queryFn: () => api<View>(`/v1/admin/email-log?${new URLSearchParams({ ...(dq ? { q: dq } : {}), ...(status ? { status } : {}) })}`),
    refetchInterval: 30_000,
  });
  const [error, setError] = useState<unknown>(null);

  async function unsuppress(email: string) {
    if (!window.confirm(t("unsuppressConfirm", { email }))) return;
    setError(null);
    try {
      await api(`/v1/admin/email-suppressions/${encodeURIComponent(email)}`, { method: "DELETE" });
      await qc.invalidateQueries({ queryKey: ["admin-email"] });
    } catch (e) {
      setError(e);
    }
  }

  return (
    <div className="space-y-6">
      <header>
        <h1 className="flex items-center gap-2 font-display text-2xl font-bold"><Mail size={22} /> {t("title")}</h1>
        <p className="mt-1 text-sm text-ink-soft">{t("subtitle")}</p>
      </header>
      <EmailTabs />

      <div className="flex flex-wrap gap-2">
        {STATUSES.map((s) => (
          <button key={s} type="button" onClick={() => setStatus(status === s ? "" : s)}
                  className={`rounded-full px-3 py-1.5 text-xs font-semibold ${TONE[s]} ${status === s ? "ring-2 ring-cobalt" : ""}`}>
            {t(`status.${s}`)} · {v.data?.last_7_days[s] ?? 0}
          </button>
        ))}
        <span className="self-center text-xs text-ink-soft">{t("last7")}</span>
      </div>

      <label className="relative block">
        <Search size={16} className="absolute start-3 top-1/2 -translate-y-1/2 text-ink-soft" />
        <input className="input w-full ps-9" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("searchHint")} />
      </label>

      <ProblemNote error={v.error ?? error} fallback={t("loadFailed")} />

      <section className="panel overflow-x-auto">
        {v.isLoading ? <div className="skeleton h-40" /> : null}
        {v.data && v.data.items.length === 0 ? <p className="p-8 text-center text-sm text-ink-soft">{t("empty")}</p> : null}
        {v.data && v.data.items.length > 0 ? (
          <table className="w-full min-w-[680px] text-sm">
            <thead>
              <tr className="border-b border-ink/10 text-xs uppercase tracking-wide text-ink-soft">
                <th className="px-4 py-2 text-start">{t("to")}</th>
                <th className="px-4 py-2 text-start">{t("subject")}</th>
                <th className="px-4 py-2 text-start">{t("statusCol")}</th>
                <th className="px-4 py-2 text-start">{t("when")}</th>
              </tr>
            </thead>
            <tbody>
              {v.data.items.map((r) => (
                <tr key={r.id} className="border-b border-ink/5 align-top">
                  <td className="px-4 py-2.5" dir="ltr">{r.to_email}</td>
                  <td className="px-4 py-2.5">
                    <p className="line-clamp-1">{r.subject}</p>
                    {r.kind ? <p className="font-mono text-[11px] text-ink-soft">{r.kind}</p> : null}
                    {r.error ? <p className="mt-0.5 line-clamp-2 text-xs text-rose-700">{r.error}</p> : null}
                  </td>
                  <td className="px-4 py-2.5">
                    <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${TONE[r.status] ?? ""}`}>{t(`status.${r.status}`)}</span>
                  </td>
                  <td className="whitespace-nowrap px-4 py-2.5 text-ink-soft">
                    {f.dateTime(new Date(r.updated_at ?? r.created_at), { dateStyle: "short", timeStyle: "short" })}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : null}
      </section>

      <section className="panel space-y-3 p-5">
        <div>
          <h2 className="flex items-center gap-2 font-display text-lg font-bold"><MailX size={18} /> {t("suppressedTitle")}</h2>
          <p className="text-sm text-ink-soft">{t("suppressedHint")}</p>
        </div>
        {v.data && v.data.suppressed.length === 0 ? <p className="text-sm text-ink-soft">{t("noneSuppressed")}</p> : null}
        <ul className="divide-y divide-ink/5">
          {v.data?.suppressed.map((s) => (
            <li key={s.email} className="flex flex-wrap items-center gap-3 py-2.5">
              <span className="min-w-0 flex-1 truncate font-medium" dir="ltr">{s.email}</span>
              <span className="rounded bg-ink/5 px-1.5 py-0.5 text-[11px] font-semibold">{t(`reason.${s.reason}`)}</span>
              <span className="text-xs text-ink-soft">{f.dateTime(new Date(s.created_at), { dateStyle: "medium" })}</span>
              <button type="button" onClick={() => unsuppress(s.email)} className="btn-ghost text-xs">
                <RotateCcw size={14} /> {t("unsuppress")}
              </button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
