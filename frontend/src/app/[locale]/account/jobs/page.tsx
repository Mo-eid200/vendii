"use client";

import { useQuery } from "@tanstack/react-query";
import { BriefcaseBusiness, FileUser, Globe2, MapPin, Plane, SlidersHorizontal } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { MatchBadge, MatchReasons } from "@/components/jobs/Match";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { ForYouJob } from "@/lib/career";
import { formatMoney, relativeTime } from "@/lib/format";
import { mediaUrl } from "@/lib/media";

const PERIODS = new Set(["month", "week", "day", "year", "hour"]);

type Page = { has_profile: boolean; needs_more: boolean; items: ForYouJob[]; considered: number };

/** Open jobs ranked by how well they fit the person's career profile, each with the reasons. */
export default function JobsForYouPage() {
  const t = useTranslations("jobsForYou");
  const tp = useTranslations("period");
  const locale = useLocale();
  const [visa, setVisa] = useState(false);
  const q = useQuery({
    queryKey: ["jobs-for-you", visa, locale],
    queryFn: () => api<Page>("/v1/jobs/for-you", { query: { limit: 30, visa }, locale }),
  });

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end gap-3">
        <div className="me-auto">
          <h1 className="text-[30px] font-bold">{t("title")}</h1>
          <p className="max-w-2xl text-ink-soft">{t("intro")}</p>
        </div>
        <Link href="/account/career" className="btn-outline"><SlidersHorizontal size={17} /> {t("editProfile")}</Link>
      </div>

      <div className="flex flex-wrap gap-2">
        <button type="button" className={`chip h-10 px-4 ${!visa ? "chip-on" : ""}`} aria-pressed={!visa} onClick={() => setVisa(false)}>{t("all")}</button>
        <button type="button" className={`chip h-10 px-4 ${visa ? "chip-on" : ""}`} aria-pressed={visa} onClick={() => setVisa(true)}>
          <Plane size={15} /> {t("visaOnly")}
        </button>
      </div>

      {q.isPending ? (
        <ul className="space-y-3" aria-busy="true">{[0, 1, 2].map((i) => <li key={i} className="panel h-32 animate-pulse" />)}</ul>
      ) : q.isError ? (
        <p className="panel p-6 text-ink-soft">
          {q.error instanceof ApiError && q.error.problem.code === "no_personal_account" ? t("noPersonalAccount") : t("loadFailed")}
        </p>
      ) : !q.data.has_profile || q.data.needs_more ? (
        <div className="panel space-y-3 p-8 text-center">
          <FileUser size={30} className="mx-auto text-cobalt" />
          <p className="text-lg font-semibold">{q.data.needs_more ? t("moreTitle") : t("startTitle")}</p>
          <p className="mx-auto max-w-md text-ink-soft">{q.data.needs_more ? t("more") : t("start")}</p>
          <Link href="/account/career" className="btn-primary inline-flex">{t("startCta")}</Link>
        </div>
      ) : q.data.items.length ? (
        <>
          <p className="text-sm text-ink-soft">{t("count", { n: q.data.items.length, considered: q.data.considered })}</p>
          <ul className="space-y-3">
            {q.data.items.map((job) => {
              const pay = job.salary ? formatMoney({ amount: job.salary.amount, currency: job.salary.currency ?? "EUR" }, locale) : null;
              const chips = [...job.employment_type, ...job.work_mode, ...(job.experience_level ? [job.experience_level] : [])];
              const logo = mediaUrl(job.company?.avatar_key);
              return (
                <li key={job.id} className="panel p-4 sm:p-5">
                  <div className="flex gap-4">
                    <span aria-hidden className="flex h-12 w-12 shrink-0 items-center justify-center overflow-hidden rounded-[var(--radius-control)] bg-cobalt-tint font-bold text-cobalt">
                      {/* eslint-disable-next-line @next/next/no-img-element */}
                      {logo ? <img src={logo} alt="" className="h-full w-full object-cover" /> : job.company?.name?.[0]?.toUpperCase() ?? <BriefcaseBusiness size={20} />}
                    </span>
                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex flex-wrap items-start gap-2">
                        <Link href={`/l/${job.code}`} className="me-auto text-lg font-semibold hover:underline" dir="auto">{job.title}</Link>
                        <MatchBadge score={job.match.score} />
                      </div>
                      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
                        {job.company && (job.company.handle
                          ? <Link href={`/u/${job.company.handle}`} className="font-medium text-ink hover:underline" dir="auto">{job.company.name}</Link>
                          : <span className="font-medium text-ink" dir="auto">{job.company.name}</span>)}
                        {job.location && <span className="inline-flex items-center gap-1" dir="auto"><MapPin size={14} /> {job.location}</span>}
                        {job.published_at && <span>{relativeTime(job.published_at, locale)}</span>}
                        {pay && <span className="font-semibold text-ink tabular">{pay}{job.salary?.period && PERIODS.has(job.salary.period) ? ` / ${tp(job.salary.period)}` : ""}</span>}
                      </p>
                      {(chips.length > 0 || job.visa_sponsorship || job.work_permit_support) && (
                        <p className="flex flex-wrap gap-1.5">
                          {chips.map((c) => <span key={c} className="rounded-full bg-canvas px-2.5 py-1 text-xs font-medium" dir="auto">{c}</span>)}
                          {job.visa_sponsorship && <span className="inline-flex items-center gap-1 rounded-full bg-trust/10 px-2.5 py-1 text-xs font-semibold text-trust"><Plane size={12} /> {t("sponsors")}</span>}
                          {job.work_permit_support && <span className="inline-flex items-center gap-1 rounded-full bg-trust/10 px-2.5 py-1 text-xs font-semibold text-trust"><Globe2 size={12} /> {t("permitHelp")}</span>}
                        </p>
                      )}
                      <div className="pt-1"><MatchReasons match={job.match} max={4} /></div>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        </>
      ) : !q.data.considered ? (
        <Empty title={visa ? t("noVisaTitle") : t("noJobsTitle")} body={visa ? t("noVisa") : t("noJobs")} />
      ) : (
        <Empty title={t("noFitTitle")} body={t("noFit")} />
      )}
    </div>
  );
}

function Empty({ title, body }: { title: string; body: string }) {
  return (
    <div className="panel space-y-2 p-8 text-center">
      <p className="font-semibold">{title}</p>
      <p className="mx-auto max-w-md text-ink-soft">{body}</p>
    </div>
  );
}
