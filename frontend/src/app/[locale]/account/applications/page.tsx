"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { BriefcaseBusiness, MessageCircle } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { MatchBadge } from "@/components/jobs/Match";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import type { MyApplication } from "@/lib/career";

type Page = { items: MyApplication[]; next_cursor: string | null };

const TONE: Record<string, string> = {
  applied: "bg-canvas text-ink-soft", shortlisted: "bg-cobalt-tint text-cobalt", interview: "bg-signal-tint text-ink",
  offer: "bg-trust-tint text-trust", hired: "bg-trust text-white", rejected: "bg-canvas text-ink-faint", withdrawn: "bg-canvas text-ink-faint",
};

/** Every job the person applied to, newest first: where each one stands, the fit, and the chat with the employer. */
export default function MyApplicationsPage() {
  const t = useTranslations("myApplications");
  const locale = useLocale();
  const q = useInfiniteQuery({
    queryKey: ["my-applications"],
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => api<Page>("/v1/me/applications", { query: { cursor: pageParam ?? undefined, limit: 20 } }),
    getNextPageParam: (last) => last.next_cursor,
  });
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];
  const date = (iso: string) => new Date(iso).toLocaleDateString(locale, { day: "numeric", month: "short", year: "numeric" });

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[30px] font-bold">{t("title")}</h1>
        <p className="text-ink-soft">{t("intro")}</p>
      </div>
      {q.isPending ? (
        <ul className="space-y-3" aria-busy="true">{[0, 1, 2].map((i) => <li key={i} className="panel h-20 animate-pulse" />)}</ul>
      ) : q.isError ? (
        <p className="panel p-6 text-ink-soft">{t("loadFailed")}</p>
      ) : rows.length ? (
        <ul className="space-y-3">
          {rows.map((a) => {
            const closed = a.job_status !== "active";
            return (
              <li key={a.id} className="panel flex flex-wrap items-center gap-3 p-4">
                <span aria-hidden className="flex h-11 w-11 shrink-0 items-center justify-center rounded-[var(--radius-control)] bg-cobalt-tint text-cobalt">
                  <BriefcaseBusiness size={20} />
                </span>
                <div className="min-w-0 flex-1">
                  {a.code && !closed
                    ? <Link href={`/l/${a.code}`} className="block truncate font-semibold hover:underline" dir="auto">{a.title}</Link>
                    : <p className="truncate font-semibold" dir="auto">{a.title}</p>}
                  <p className="truncate text-sm text-ink-soft">
                    {a.company_handle
                      ? <Link href={`/u/${a.company_handle}`} className="hover:underline" dir="auto">{a.company}</Link>
                      : <span dir="auto">{a.company}</span>}
                    {" · "}{t("sent", { date: date(a.created_at) })}
                    {closed && <> · {t("jobClosed")}</>}
                  </p>
                </div>
                {a.match_score != null && <MatchBadge score={a.match_score} />}
                <span className={`badge h-7 px-2.5 text-xs ${TONE[a.status] ?? ""}`}>{t(`status.${a.status}`)}</span>
                {a.conversation_id && (
                  <Link href={`/inbox?c=${a.conversation_id}`} className="btn-icon" aria-label={t("openChat")} title={t("openChat")}>
                    <MessageCircle size={18} />
                  </Link>
                )}
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="panel space-y-3 p-8 text-center">
          <p className="font-semibold">{t("emptyTitle")}</p>
          <p className="text-ink-soft">{t("empty")}</p>
          <Link href="/account/jobs" className="btn-primary inline-flex">{t("browse")}</Link>
        </div>
      )}
      {q.hasNextPage && (
        <div className="text-center">
          <button type="button" className="btn-outline" disabled={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>{t("more")}</button>
        </div>
      )}
    </div>
  );
}
