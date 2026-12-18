"use client";

import { useQuery } from "@tanstack/react-query";
import { FileUser, Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { JobMatch } from "@/lib/career";
import { MatchBadge, MatchReasons } from "./Match";

/** On a job's page: how well it fits the signed-in person, or a nudge to set up the career profile that tells. */
export function JobFit({ listingId }: { listingId: string }) {
  const t = useTranslations("match");
  const q = useQuery({
    queryKey: ["job-match", listingId],
    queryFn: () => api<{ has_profile: boolean; needs_more: boolean; match: JobMatch | null }>(`/v1/listings/${listingId}/match`),
    retry: false,
  });
  if (!q.data) return null;   // loading, or no fit to show (a business-only login, a job gone): stay out of the way
  if (!q.data.match) {
    return (
      <Link href="/account/career" className="flex items-start gap-3 rounded-[var(--radius-control)] bg-canvas p-3 text-sm hover:bg-cobalt-tint">
        <FileUser size={18} className="mt-0.5 shrink-0 text-cobalt" />
        <span><b>{t("setupTitle")}</b><span className="block text-ink-soft">{q.data.needs_more ? t("setupMore") : t("setup")}</span></span>
      </Link>
    );
  }
  return (
    <div className="space-y-2 rounded-[var(--radius-control)] bg-canvas p-3">
      <p className="flex items-center gap-2 font-semibold">
        <Sparkles size={16} className="text-cobalt" /> <span className="me-auto">{t(`level.${q.data.match.level}`)}</span>
        <MatchBadge score={q.data.match.score} />
      </p>
      <MatchReasons match={q.data.match} max={5} />
    </div>
  );
}
