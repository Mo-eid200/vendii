import { BriefcaseBusiness, Globe2, MapPin, Plane, Sparkles } from "lucide-react";
import { getTranslations } from "next-intl/server";
import { Link } from "@/i18n/routing";
import { formatMoney, relativeTime } from "@/lib/format";
import type { JobRow as Job } from "@/lib/types";

const PERIODS = new Set(["month", "week", "day", "year", "hour"]);

/** One open position on a company's page: title, where, how, pay, and whether it hires from abroad. */
export async function JobRow({ job, locale }: { job: Job; locale: string }) {
  const t = await getTranslations("profile");
  const tp = await getTranslations("period");
  const pay = job.salary ? formatMoney({ amount: job.salary.amount, currency: job.salary.currency ?? "EUR" }, locale) : null;
  const chips = [...job.employment_type, ...job.work_mode, ...(job.experience_level ? [job.experience_level] : [])];
  return (
    <li>
      <Link href={`/l/${job.code}`}
            className="panel group flex gap-4 p-4 transition hover:border-ink/20 focus-visible:ring-2 focus-visible:ring-cobalt sm:p-5">
        <span aria-hidden className="mt-0.5 flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--radius-control)] bg-cobalt-tint text-cobalt">
          <BriefcaseBusiness size={20} />
        </span>
        <span className="min-w-0 flex-1 space-y-1.5">
          <span className="flex flex-wrap items-center gap-2">
            <span className="text-lg font-semibold group-hover:underline" dir="auto">{job.title}</span>
            {job.promoted && <span className="inline-flex items-center gap-1 rounded-full bg-signal/15 px-2 py-0.5 text-xs font-semibold"><Sparkles size={12} /> {t("featuredJob")}</span>}
          </span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-ink-soft">
            {job.category && <span dir="auto">{job.category}</span>}
            {job.location && <span className="inline-flex items-center gap-1" dir="auto"><MapPin size={14} /> {job.location}</span>}
            {job.published_at && <span>{relativeTime(job.published_at, locale)}</span>}
          </span>
          {chips.length > 0 && (
            <span className="flex flex-wrap gap-1.5">
              {chips.map((c) => <span key={c} className="rounded-full bg-canvas px-2.5 py-1 text-xs font-medium" dir="auto">{c}</span>)}
            </span>
          )}
          {(job.visa_sponsorship || job.work_permit_support) && (
            <span className="flex flex-wrap gap-1.5">
              {job.visa_sponsorship && <span className="inline-flex items-center gap-1 rounded-full bg-trust/10 px-2.5 py-1 text-xs font-semibold text-trust"><Plane size={12} /> {t("visaSponsorship")}</span>}
              {job.work_permit_support && <span className="inline-flex items-center gap-1 rounded-full bg-trust/10 px-2.5 py-1 text-xs font-semibold text-trust"><Globe2 size={12} /> {t("permitSupport")}</span>}
            </span>
          )}
        </span>
        {pay && (
          <span className="shrink-0 text-end">
            <span className="block font-bold tabular">{pay}</span>
            {job.salary?.period && PERIODS.has(job.salary.period) && <span className="block text-xs text-ink-soft">{tp(job.salary.period)}</span>}
          </span>
        )}
      </Link>
    </li>
  );
}
