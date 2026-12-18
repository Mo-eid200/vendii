"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle, ArrowLeft, ArrowRight, BellRing, Briefcase, CheckCircle2, ChevronDown, CircleSlash, Columns3, List,
  Loader2, MessageCircle, Plane, ShieldAlert, X, XCircle,
} from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Avatar } from "@/components/Avatar";
import { MatchBadge } from "@/components/jobs/Match";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { fitLines, hiresAbroad, neighbours, STAGES, STATUSES, STATUS_TONE, type Applicant, type ApplicantsPage, type ScreeningQ } from "@/lib/hiring";
import { mediaUrl } from "@/lib/media";

type View = "list" | "board";

/**
 * Everyone who applied to one job, for the hiring team: ranked by how well the CV fits and the preferred answers
 * (a missed must-have goes last), as a list or a board of stages, with the reasons, a private team note and the chat.
 */
export default function ApplicantsPage() {
  const { id } = useParams<{ id: string }>();
  const t = useTranslations("applicants");
  const locale = useLocale();
  const qc = useQueryClient();
  const [open, setOpen] = useState<string | null>(null);
  const [filter, setFilter] = useState<string | null>(null);
  const [visaOnly, setVisaOnly] = useState(false);
  const [sort, setSort] = useState<"best" | "newest">("best");
  const [view, setView] = useState<View>("list");
  const [error, setError] = useState<string | null>(null);
  const [moving, setMoving] = useState<string | null>(null);
  const key = ["applications", id, sort];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api<ApplicantsPage>(`/v1/listings/${id}/applications`, { query: { sort } }),
  });

  async function setStatus(appId: string, status: string) {
    setError(null);
    setMoving(appId);
    try {
      await api(`/v1/applications/${appId}/status`, { method: "POST", body: { status } });
    } catch (err) {
      setError(err instanceof ApiError && err.problem.code === "application_withdrawn" ? t("withdrawnLocked") : t("moveFailed"));
    } finally {
      setMoving(null);
      await qc.invalidateQueries({ queryKey: ["applications", id] });
    }
  }

  if (q.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-40" /></div>;
  if (!q.data) return <p className="panel p-6 text-ink-soft">{t("notFound")}</p>;
  const { job, items } = q.data;
  const abroad = hiresAbroad(job.work_authorization);
  const visaCount = items.filter((a) => a.needs_visa && a.status !== "rejected" && a.status !== "withdrawn").length;
  const base = visaOnly ? items.filter((a) => a.needs_visa) : items;
  const shown = filter ? base.filter((a) => a.status === filter) : base;
  const counts = Object.fromEntries(STATUSES.map((s) => [s, base.filter((a) => a.status === s).length]));
  const date = (iso: string) => new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(iso));
  const openInList = (appId: string) => { setView("list"); setFilter(null); setOpen(appId); };

  return (
    <div className="space-y-5">
      <Link href="/account/hiring" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("backHiring")}
      </Link>
      <div className="flex flex-wrap items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#12302b] text-white"><Briefcase size={22} /></span>
        <div className="me-auto min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="truncate text-ink-soft">{job.title} · {t("count", { n: items.length })}</p>
          <p className="mt-1 inline-flex items-center gap-1.5 text-xs text-ink-faint"><BellRing size={13} /> {t("notifyHint")}</p>
        </div>
        <div className="flex gap-1 rounded-full bg-canvas p-1" role="group" aria-label={t("view")}>
          <button type="button" aria-pressed={view === "list"} onClick={() => setView("list")}
                  className={`chip h-9 border-0 px-3 ${view === "list" ? "chip-on" : "bg-transparent"}`}><List size={15} /> {t("viewList")}</button>
          <button type="button" aria-pressed={view === "board"} onClick={() => setView("board")}
                  className={`chip h-9 border-0 px-3 ${view === "board" ? "chip-on" : "bg-transparent"}`}><Columns3 size={15} /> {t("viewBoard")}</button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <label className="inline-flex items-center gap-2 text-sm">
          <span className="text-ink-soft">{t("sortBy")}</span>
          <select className="field h-10 w-auto py-0" value={sort} onChange={(e) => setSort(e.target.value as "best" | "newest")}>
            <option value="best">{t("sortBest")}</option>
            <option value="newest">{t("sortNewest")}</option>
          </select>
        </label>
        {(abroad || visaCount > 0) && (
          <button type="button" aria-pressed={visaOnly} onClick={() => setVisaOnly(!visaOnly)}
                  className={`chip h-10 px-4 ${visaOnly ? "chip-on" : ""}`}>
            <Plane size={15} /> {t("needsVisaFilter", { n: visaCount })}
          </button>
        )}
        {sort === "best" && <p className="w-full text-xs text-ink-faint sm:ms-auto sm:w-auto">{t("rankHint")}</p>}
      </div>

      {error && (
        <p role="alert" className="flex items-center gap-2 rounded-[var(--radius-control)] bg-danger-tint p-3 text-sm text-danger">
          <AlertCircle size={16} /> <span className="me-auto">{error}</span>
          <button type="button" className="btn-ghost h-8 w-8 p-0" aria-label={t("dismiss")} onClick={() => setError(null)}><X size={15} /></button>
        </p>
      )}

      {view === "board" ? (
        <Board items={base} moving={moving} onMove={setStatus} onOpen={openInList} />
      ) : (
        <>
          <div className="scroller" role="tablist">
            <button role="tab" aria-selected={!filter} onClick={() => setFilter(null)} className={`chip shrink-0 ${!filter ? "chip-on" : ""}`}>{t("all")} · {base.length}</button>
            {STATUSES.map((s) => (
              <button key={s} role="tab" aria-selected={filter === s} onClick={() => setFilter(s)} className={`chip shrink-0 ${filter === s ? "chip-on" : ""}`}>
                {t(`status.${s}`)} · {counts[s]}
              </button>
            ))}
          </div>

          {shown.length === 0 && <div className="panel p-10 text-center text-ink-soft">{t("none")}</div>}

          <ul className="space-y-3">
            {shown.map((a) => (
              <Row key={a.id} a={a} screening={job.screening} isOpen={open === a.id} moving={moving === a.id} date={date}
                   onToggle={() => setOpen(open === a.id ? null : a.id)} onMove={(s) => void setStatus(a.id, s)}
                   onNoteSaved={() => void qc.invalidateQueries({ queryKey: ["applications", id] })} />
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

function Signals({ a }: { a: Applicant }) {
  const t = useTranslations("applicants");
  return (
    <>
      {a.rank != null && <MatchBadge score={a.rank} />}
      {a.must_missed.length > 0 && (
        <span className="badge h-7 gap-1 bg-danger-tint px-2.5 text-xs text-danger" title={t("mustMissed")}><ShieldAlert size={13} /> {t("mustShort")}</span>
      )}
      {a.needs_visa && (
        <span className="badge h-7 gap-1 bg-cobalt-tint px-2.5 text-xs text-cobalt" title={t("needsVisa")}><Plane size={13} /> {t("visaShort")}</span>
      )}
    </>
  );
}

function Row({ a, screening, isOpen, moving, date, onToggle, onMove, onNoteSaved }: {
  a: Applicant; screening: ScreeningQ[]; isOpen: boolean; moving: boolean; date(iso: string): string;
  onToggle(): void; onMove(status: string): void; onNoteSaved(): void;
}) {
  const t = useTranslations("applicants");
  const ta = useTranslations("apply");
  const locale = useLocale();
  const p = a.profile;
  const name = p.full_name || a.display_name;
  const byId = Object.fromEntries(screening.map((x) => [x.id, x]));
  const names = typeof Intl.DisplayNames === "function" ? new Intl.DisplayNames([locale], { type: "language" }) : null;
  const lines = fitLines(a, (c) => names?.of(c) ?? c);
  const found = new Set((a.fit?.skills ?? []).map((s) => s.toLowerCase()));
  const withdrawn = a.status === "withdrawn";

  return (
    <li className="panel overflow-hidden">
      <div className="flex flex-wrap items-center gap-3 p-4">
        <Avatar name={name} images={{ small: mediaUrl(a.avatar_key) }} size="sm" />
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold">{name}</p>
          <p className="truncate text-sm text-ink-soft">
            {[p.headline, p.years_experience != null ? t("years", { n: p.years_experience }) : null, p.location].filter(Boolean).join(" · ")}
          </p>
        </div>
        <Signals a={a} />
        {screening.some((x) => x.preferred) && (
          <span className={`badge h-7 px-2.5 text-xs ${a.mismatches === 0 ? "bg-trust-tint text-trust" : "bg-signal-tint text-ink"}`}>
            {t("fit", { m: a.matches, total: a.matches + a.mismatches })}
          </span>
        )}
        <span className={`badge h-7 px-2.5 text-xs ${STATUS_TONE[a.status] ?? ""}`}>{t(`status.${a.status}`)}</span>
        <span className="text-xs text-ink-faint">{date(a.created_at)}</span>
        <button className="btn-icon" aria-expanded={isOpen} aria-label={t("details")} onClick={onToggle}>
          <ChevronDown size={18} className={`transition-transform ${isOpen ? "rotate-180" : ""}`} />
        </button>
      </div>

      {isOpen && (
        <div className="appear space-y-4 border-t border-line bg-canvas/50 p-4">
          {lines.length > 0 && (
            <div className="rounded-[var(--radius-control)] bg-surface p-3">
              <p className="mb-1.5 text-sm font-semibold">{t("why")}</p>
              <ul className="space-y-1 text-sm">
                {lines.map((l) => (
                  <li key={l.key} className="flex items-start gap-1.5">
                    {l.tone === "good" ? <CheckCircle2 size={15} className="mt-0.5 shrink-0 text-trust" />
                      : l.tone === "bad" ? <CircleSlash size={15} className="mt-0.5 shrink-0 text-danger" />
                        : <AlertCircle size={15} className="mt-0.5 shrink-0 text-ink-faint" />}
                    <span className={l.tone === "good" ? "" : "text-ink-soft"} dir="auto">{t(l.key, l.values)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1 text-sm">
              {p.email && <p dir="ltr" className="text-start">{p.email}</p>}
              {p.phone && <p dir="ltr" className="text-start">{p.phone}</p>}
              {a.needs_visa != null && (
                <p className="inline-flex items-center gap-1.5 text-ink-soft"><Plane size={14} /> {a.needs_visa ? t("needsVisa") : t("noVisa")}</p>
              )}
              {p.skills?.length ? (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {p.skills.map((s) => (
                    <span key={s} className={found.has(s.toLowerCase()) ? "badge bg-trust-tint text-trust" : "badge-quiet"}>{s}</span>
                  ))}
                </div>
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
                    <span>
                      <span className="text-ink-soft">{qq.text}</span> — <b>{qq.kind === "yes_no" ? ta(ans.answer as "yes" | "no") : ans.answer}</b>
                      {qq.must && <span className="ms-1.5 text-xs font-semibold text-ink-faint">{t("mustLabel")}</span>}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
          {a.note && <p className="whitespace-pre-line rounded-[var(--radius-control)] bg-surface p-3 text-sm" dir="auto">{a.note}</p>}
          <TeamNote id={a.id} initial={a.team_note} onSaved={onNoteSaved} />
          {a.status_changed_at && <p className="text-xs text-ink-faint">{t("inStage", { date: date(a.status_changed_at) })}</p>}
          <div className="flex flex-wrap gap-2">
            {a.conversation_id && (
              <Link href={`/inbox?c=${a.conversation_id}`} className="btn-primary h-10 px-4 text-sm"><MessageCircle size={16} /> {t("openChat")}</Link>
            )}
            {withdrawn ? <p className="self-center text-sm text-ink-soft">{t("withdrawnLocked")}</p>
              : STATUSES.filter((s) => s !== a.status && s !== "applied").map((s) => (
                <button key={s} className={`chip h-10 ${s === "rejected" ? "text-danger" : ""}`} disabled={moving} onClick={() => onMove(s)}>{t(`move.${s}`)}</button>
              ))}
          </div>
        </div>
      )}
    </li>
  );
}

function TeamNote({ id, initial, onSaved }: { id: string; initial: string; onSaved(): void }) {
  const t = useTranslations("applicants");
  const [text, setText] = useState(initial);
  const [state, setState] = useState<"idle" | "saving" | "saved" | "failed">("idle");
  const dirty = text.trim() !== initial.trim();
  async function save() {
    setState("saving");
    try {
      await api(`/v1/applications/${id}/team-note`, { method: "PUT", body: { note: text } });
      setState("saved");
      onSaved();
    } catch {
      setState("failed");
    }
  }
  return (
    <div className="space-y-2">
      <label className="block">
        <span className="label">{t("teamNote")}</span>
        <textarea className="field h-20 py-2.5 text-sm" value={text} maxLength={2000} placeholder={t("teamNotePlaceholder")} dir="auto"
                  onChange={(e) => { setText(e.target.value); setState("idle"); }} />
      </label>
      <div className="flex items-center gap-3">
        <button type="button" className="btn-outline h-9 px-4 text-sm" disabled={!dirty || state === "saving"} onClick={() => void save()}>
          {state === "saving" && <Loader2 size={15} className="animate-spin" />} {t("saveNote")}
        </button>
        {state === "saved" && !dirty && <span className="text-sm text-trust">{t("saved")}</span>}
        {state === "failed" && <span className="text-sm text-danger" role="alert">{t("moveFailed")}</span>}
      </div>
    </div>
  );
}

/** The stages side by side; each card moves one stage back or forward, or out (rejected). */
function Board({ items, moving, onMove, onOpen }: {
  items: Applicant[]; moving: string | null; onMove(id: string, status: string): void; onOpen(id: string): void;
}) {
  const t = useTranslations("applicants");
  const rejected = items.filter((a) => a.status === "rejected").length;
  return (
    <div className="space-y-2">
      <div className="-mx-1 flex snap-x gap-3 overflow-x-auto px-1 pb-2">
        {STAGES.map((stage) => {
          const col = items.filter((a) => a.status === stage);
          return (
            <section key={stage} className="w-64 shrink-0 snap-start rounded-[var(--radius-card)] bg-canvas p-2" aria-label={t(`status.${stage}`)}>
              <h2 className="flex items-center justify-between px-2 py-1.5 text-sm font-bold">
                {t(`status.${stage}`)} <span className="tabular text-ink-faint">{col.length}</span>
              </h2>
              {col.length === 0 && <p className="px-2 py-4 text-center text-xs text-ink-faint">{t("boardEmpty")}</p>}
              <ul className="space-y-2">
                {col.map((a) => {
                  const { prev, next } = neighbours(a.status);
                  const name = a.profile.full_name || a.display_name;
                  return (
                    <li key={a.id} className="panel space-y-2 p-3">
                      <button type="button" className="block w-full text-start" onClick={() => onOpen(a.id)} aria-label={t("openDetails")}>
                        <p className="truncate font-semibold">{name}</p>
                        {a.profile.headline && <p className="truncate text-xs text-ink-soft">{a.profile.headline}</p>}
                      </button>
                      <div className="flex flex-wrap items-center gap-1.5"><Signals a={a} /></div>
                      <div className="flex items-center gap-1">
                        <button type="button" className="btn-ghost h-8 w-8 p-0" disabled={!prev || moving === a.id} aria-label={t("prev")}
                                onClick={() => prev && onMove(a.id, prev)}><ArrowLeft size={15} className="rtl:rotate-180" /></button>
                        <button type="button" className="btn-ghost h-8 w-8 p-0" disabled={!next || moving === a.id} aria-label={t("next")}
                                onClick={() => next && onMove(a.id, next)}><ArrowRight size={15} className="rtl:rotate-180" /></button>
                        {moving === a.id && <Loader2 size={15} className="animate-spin text-ink-faint" />}
                        <button type="button" className="btn-ghost ms-auto h-8 px-2 text-xs text-danger" disabled={moving === a.id}
                                onClick={() => onMove(a.id, "rejected")}>{t("move.rejected")}</button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            </section>
          );
        })}
      </div>
      {rejected > 0 && <p className="text-sm text-ink-soft">{t("rejectedCount", { n: rejected })}</p>}
    </div>
  );
}
