"use client";

import { useQuery } from "@tanstack/react-query";
import { Briefcase, ChevronRight, Plane, Plus, Sparkles, Users } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { STAGES, STATUS_TONE, stageCount, type HiringJob, type HiringTotals } from "@/lib/hiring";
import { useWorkspace } from "@/lib/workspace";

const LISTING_STATUSES = new Set(["active", "draft", "pending_review", "paused", "expired", "rejected", "under_offer", "reserved"]);

/** Every job the company (or person) posted, with its applicants per stage, newest activity first. */
export default function HiringPage() {
  const t = useTranslations("hiring");
  const ta = useTranslations("applicants");
  const ts = useTranslations("account.status");
  const locale = useLocale();
  const ws = useWorkspace();
  const [openOnly, setOpenOnly] = useState(true);
  const q = useQuery({
    queryKey: ["hiring", ws.business?.account_id ?? "me", openOnly],
    queryFn: () => api<{ jobs: HiringJob[]; totals: HiringTotals }>("/v1/me/hiring", { query: { open_only: openOnly } }),
    enabled: ws.ready,
  });
  const date = (iso: string) => new Intl.DateTimeFormat(locale, { day: "numeric", month: "short" }).format(new Date(iso));
  const totals = q.data?.totals;
  const jobs = q.data?.jobs ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-[#12302b] text-white"><Briefcase size={22} /></span>
        <div className="me-auto min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="text-ink-soft">{t("intro")}</p>
        </div>
        <Link href="/sell" className="btn-primary"><Plus size={18} /> {t("postJob")}</Link>
      </div>

      {totals && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Tile label={t("openJobs")} value={totals.open_jobs} />
          <Tile label={t("toReview")} value={totals.new} tone={totals.new ? "text-cobalt" : ""} />
          <Tile label={t("interviews")} value={totals.interview} />
          <Tile label={t("hired")} value={totals.hired} tone={totals.hired ? "text-trust" : ""} />
        </div>
      )}
      {totals && totals.total > 0 && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-soft">
          <span className="inline-flex items-center gap-1.5"><Users size={15} /> {t("thisWeek", { n: totals.this_week })}</span>
          <span className="inline-flex items-center gap-1.5"><Sparkles size={15} /> {t("strong", { n: totals.strong })}</span>
          {totals.need_visa > 0 && <span className="inline-flex items-center gap-1.5"><Plane size={15} /> {t("needVisa", { n: totals.need_visa })}</span>}
        </p>
      )}

      <div className="flex gap-2" role="group" aria-label={t("show")}>
        <button type="button" aria-pressed={openOnly} onClick={() => setOpenOnly(true)} className={`chip h-10 px-4 ${openOnly ? "chip-on" : ""}`}>{t("openOnly")}</button>
        <button type="button" aria-pressed={!openOnly} onClick={() => setOpenOnly(false)} className={`chip h-10 px-4 ${!openOnly ? "chip-on" : ""}`}>{t("allJobs")}</button>
      </div>

      {q.isLoading && <div className="space-y-3"><div className="skeleton h-28" /><div className="skeleton h-28" /></div>}
      {q.isError && <p className="panel p-6 text-ink-soft">{t("failed")}</p>}

      {q.isSuccess && jobs.length === 0 && (
        <div className="panel p-10 text-center">
          <p className="font-semibold">{openOnly ? t("noneOpen") : t("none")}</p>
          <p className="mt-1 text-sm text-ink-soft">{t("noneBody")}</p>
          <Link href="/sell" className="btn-primary mt-4 inline-flex">{t("postJob")}</Link>
        </div>
      )}

      <ul className="space-y-3">
        {jobs.map((j) => (
          <li key={j.id}>
            <Link href={`/account/listings/${j.id}/applicants`} className="panel block p-4 transition-shadow hover:shadow-[var(--shadow-float)]">
              <div className="flex items-start gap-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-semibold">{j.title}</p>
                  <p className="text-sm text-ink-soft">
                    {[LISTING_STATUSES.has(j.status) ? ts(j.status) : null,
                      j.published_at ? t("posted", { date: date(j.published_at) }) : null,
                      j.last_applied_at ? t("lastApplied", { date: date(j.last_applied_at) }) : t("noApplicants")].filter(Boolean).join(" · ")}
                  </p>
                </div>
                <span className="inline-flex shrink-0 items-center gap-1 text-sm font-semibold text-cobalt">
                  {ta("count", { n: Number(j.total) })} <ChevronRight size={16} className="rtl:rotate-180" />
                </span>
              </div>
              {Number(j.total) > 0 && (
                <div className="mt-3 flex flex-wrap gap-1.5">
                  {STAGES.map((s) => (
                    <span key={s} className={`badge h-7 px-2.5 text-xs tabular ${stageCount(j, s) ? STATUS_TONE[s] : "bg-canvas text-ink-faint"}`}>
                      {ta(`status.${s}`)} · {stageCount(j, s)}
                    </span>
                  ))}
                  {Number(j.strong) > 0 && (
                    <span className="badge h-7 gap-1 bg-trust-tint px-2.5 text-xs text-trust"><Sparkles size={13} /> {t("strongShort", { n: Number(j.strong) })}</span>
                  )}
                  {Number(j.need_visa) > 0 && (
                    <span className="badge h-7 gap-1 bg-cobalt-tint px-2.5 text-xs text-cobalt"><Plane size={13} /> {t("visaShort", { n: Number(j.need_visa) })}</span>
                  )}
                </div>
              )}
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function Tile({ label, value, tone = "" }: { label: string; value: number; tone?: string }) {
  return (
    <div className="panel p-4">
      <p className="text-sm text-ink-soft">{label}</p>
      <p className={`mt-1 text-[28px] font-bold leading-none tabular ${tone}`}>{value}</p>
    </div>
  );
}
