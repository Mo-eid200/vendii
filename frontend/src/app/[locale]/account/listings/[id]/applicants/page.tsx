"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Briefcase, CheckCircle2, ChevronDown, MessageCircle, XCircle } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Avatar } from "@/components/Avatar";
import { MatchBadge } from "@/components/jobs/Match";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { mediaUrl } from "@/lib/media";

interface Question { id: string; text: string; kind: "yes_no" | "choice"; options: string[]; preferred?: string | null }
interface Application {
  id: string; display_name: string; avatar_key: string | null; conversation_id: string | null; status: string;
  matches: number; mismatches: number; note: string; created_at: string; match_score: number | null;
  answers: { id: string; answer: string }[];
  profile: {
    full_name?: string; headline?: string; email?: string; phone?: string; location?: string; years_experience?: number;
    skills?: string[]; experience?: { title: string; company: string; from: string; to: string }[];
    education?: { degree: string; school: string; year: string }[]; languages?: { language: string; level: string }[];
  };
}

const STATUSES = ["applied", "shortlisted", "interview", "offer", "hired", "rejected"] as const;
const TONE: Record<string, string> = {
  applied: "bg-canvas text-ink-soft", shortlisted: "bg-cobalt-tint text-cobalt", interview: "bg-signal-tint text-ink",
  offer: "bg-trust-tint text-trust", hired: "bg-trust text-white", rejected: "bg-danger-tint text-danger", withdrawn: "bg-canvas text-ink-faint",
};

/** Everyone who applied to one job: best fit to the screening questions first; shortlist, reject, open the chat. */
export default function ApplicantsPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("applicants");
  const ta = useTranslations("apply");
  const locale = useLocale();
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [filter, setFilter] = useState<string | null>(null);
  const q = useQuery({
    queryKey: ["applications", id],
    queryFn: () => api<{ job: { id: string; title: string; screening: Question[] }; items: Application[] }>(`/v1/listings/${id}/applications`),
  });

  async function setStatus(appId: string, status: string) {
    await api(`/v1/applications/${appId}/status`, { method: "POST", body: { status } }).catch(() => undefined);
    await qc.invalidateQueries({ queryKey: ["applications", id] });
  }

  if (q.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-40" /></div>;
  if (!q.data) return <p className="panel p-6 text-ink-soft">{t("notFound")}</p>;
  const { job, items } = q.data;
  const byId = Object.fromEntries(job.screening.map((x) => [x.id, x]));
  const shown = filter ? items.filter((a) => a.status === filter) : items;
  const counts = Object.fromEntries(STATUSES.map((s) => [s, items.filter((a) => a.status === s).length]));
  const date = (iso: string) => new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(iso));

  return (
    <div className="space-y-5">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}
      </Link>
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#12302b] text-white"><Briefcase size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="truncate text-ink-soft">{job.title} · {t("count", { n: items.length })}</p>
        </div>
      </div>

      <div className="scroller" role="tablist">
        <button role="tab" aria-selected={!filter} onClick={() => setFilter(null)} className={`chip shrink-0 ${!filter ? "chip-on" : ""}`}>{t("all")} · {items.length}</button>
        {STATUSES.map((s) => (
          <button key={s} role="tab" aria-selected={filter === s} onClick={() => setFilter(s)} className={`chip shrink-0 ${filter === s ? "chip-on" : ""}`}>
            {t(`status.${s}`)} · {counts[s]}
          </button>
        ))}
      </div>

      {shown.length === 0 && <div className="panel p-10 text-center text-ink-soft">{t("none")}</div>}

      <ul className="space-y-3">
        {shown.map((a) => {
          const p = a.profile;
          const name = p.full_name || a.display_name;
          const isOpen = open === a.id;
          return (
            <li key={a.id} className="panel overflow-hidden">
              <div className="flex flex-wrap items-center gap-3 p-4">
                <Avatar name={name} images={{ small: mediaUrl(a.avatar_key) }} size="sm" />
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{name}</p>
                  <p className="truncate text-sm text-ink-soft">
                    {[p.headline, p.years_experience != null ? t("years", { n: p.years_experience }) : null, p.location].filter(Boolean).join(" · ")}
                  </p>
                </div>
                {a.match_score != null && <MatchBadge score={a.match_score} />}
                {job.screening.some((x) => x.preferred) && (
                  <span className={`badge h-7 px-2.5 text-xs ${a.mismatches === 0 ? "bg-trust-tint text-trust" : "bg-signal-tint text-ink"}`}>
                    {t("fit", { m: a.matches, total: a.matches + a.mismatches })}
                  </span>
                )}
                <span className={`badge h-7 px-2.5 text-xs ${TONE[a.status] ?? ""}`}>{t(`status.${a.status}`)}</span>
                <span className="text-xs text-ink-faint">{date(a.created_at)}</span>
                <button className="btn-icon" aria-expanded={isOpen} aria-label={t("details")} onClick={() => setOpen(isOpen ? null : a.id)}>
                  <ChevronDown size={18} className={`transition-transform ${isOpen ? "rotate-180" : ""}`} />
                </button>
              </div>

              {isOpen && (
                <div className="appear space-y-4 border-t border-line bg-canvas/50 p-4">
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-1 text-sm">
                      {p.email && <p dir="ltr" className="text-start">{p.email}</p>}
                      {p.phone && <p dir="ltr" className="text-start">{p.phone}</p>}
                      {p.skills?.length ? (
                        <div className="flex flex-wrap gap-1.5 pt-1">{p.skills.map((s) => <span key={s} className="badge-quiet">{s}</span>)}</div>
                      ) : null}
                      {p.languages?.length ? <p className="pt-1 text-ink-soft">{p.languages.map((l) => [l.language, l.level].filter(Boolean).join(" ")).join(", ")}</p> : null}
                    </div>
                    <div className="space-y-1 text-sm">
                      {p.experience?.map((x, i) => (
                        <p key={i}><b>{x.title}</b>{x.company && ` · ${x.company}`} <span className="text-ink-faint">{[x.from, x.to].filter(Boolean).join(" – ")}</span></p>
                      ))}
                      {p.education?.map((x, i) => <p key={`e${i}`} className="text-ink-soft">{[x.degree, x.school, x.year].filter(Boolean).join(" · ")}</p>)}
                    </div>
                  </div>
                  {a.answers.length > 0 && (
                    <ul className="space-y-1.5 text-sm">
                      {a.answers.map((ans) => {
                        const qq = byId[ans.id];
                        if (!qq) return null;
                        const good = qq.preferred ? qq.preferred === ans.answer : null;
                        return (
                          <li key={ans.id} className="flex items-start gap-2">
                            {good === true ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-trust" />
                              : good === false ? <XCircle size={16} className="mt-0.5 shrink-0 text-danger" />
                              : <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-ink-faint" />}
                            <span><span className="text-ink-soft">{qq.text}</span> — <b>{qq.kind === "yes_no" ? ta(ans.answer as "yes" | "no") : ans.answer}</b></span>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  {a.note && <p className="whitespace-pre-line rounded-[var(--radius-control)] bg-surface p-3 text-sm" dir="auto">{a.note}</p>}
                  <div className="flex flex-wrap gap-2">
                    {a.conversation_id && (
                      <Link href={`/inbox?c=${a.conversation_id}`} className="btn-primary h-10 px-4 text-sm"><MessageCircle size={16} /> {t("openChat")}</Link>
                    )}
                    {STATUSES.filter((s) => s !== a.status && s !== "applied").map((s) => (
                      <button key={s} className={`chip h-10 ${s === "rejected" ? "text-danger" : ""}`} onClick={() => void setStatus(a.id, s)}>{t(`move.${s}`)}</button>
                    ))}
                  </div>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
