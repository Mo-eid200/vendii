"use client";

import { useInfiniteQuery, useQueryClient, type InfiniteData } from "@tanstack/react-query";
import { BadgeCheck, Bell, BellOff, BriefcaseBusiness, LayoutList } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { FollowedPage, FollowState } from "@/lib/types";

type Page = { items: FollowedPage[]; next_cursor: string | null };
const KEY = ["following"] as const;

/** The business pages you follow, with their open jobs and live listings, a bell for each and a way to stop. */
export default function FollowingPage() {
  const t = useTranslations("following");
  const qc = useQueryClient();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const q = useInfiniteQuery({
    queryKey: KEY,
    initialPageParam: null as string | null,
    queryFn: ({ pageParam }) => api<Page>("/v1/me/following", { query: { cursor: pageParam ?? undefined, limit: 24 } }),
    getNextPageParam: (last) => last.next_cursor,
  });
  const rows = q.data?.pages.flatMap((p) => p.items) ?? [];

  function patchRow(id: string, change: (r: FollowedPage) => FollowedPage | null) {
    qc.setQueryData<InfiniteData<Page>>(KEY, (d) => d && {
      ...d,
      pages: d.pages.map((p) => ({ ...p, items: p.items.flatMap((r) => (r.profile.id === id ? [change(r)].filter((x): x is FollowedPage => !!x) : [r])) })),
    });
  }

  async function act(row: FollowedPage, method: "PATCH" | "DELETE") {
    const path = `/v1/profiles/${encodeURIComponent(row.profile.handle ?? row.profile.id)}/follow`;
    setBusy(row.profile.id);
    setError(null);
    try {
      const s = await api<FollowState>(path, method === "PATCH" ? { method, body: { notify: !row.notify } } : { method });
      patchRow(row.profile.id, (r) => (s.following ? { ...r, notify: s.notify } : null));
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("failed"));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[30px] font-bold">{t("title")}</h1>
        <p className="text-ink-soft">{t("intro")}</p>
      </div>
      {error && <p role="alert" className="panel border-danger/30 p-3 text-sm text-danger">{error}</p>}
      {q.isPending ? (
        <ul className="space-y-3" aria-busy="true">
          {[0, 1, 2].map((i) => <li key={i} className="panel h-20 animate-pulse" />)}
        </ul>
      ) : q.isError ? (
        <p className="panel p-6 text-ink-soft">{t("loadFailed")}</p>
      ) : rows.length ? (
        <ul className="space-y-3">
          {rows.map((r) => {
            const href = `/u/${r.profile.handle ?? r.profile.id}`;
            return (
              <li key={r.profile.id} className="panel flex flex-wrap items-center gap-4 p-4">
                <Link href={href} className="flex min-w-0 flex-1 items-center gap-3">
                  <span className="flex h-14 w-14 shrink-0 items-center justify-center overflow-hidden rounded-[var(--radius-control)] bg-cobalt-tint text-xl font-bold text-cobalt">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    {r.profile.avatar.small ? <img src={r.profile.avatar.small} alt="" className="h-full w-full object-cover" /> : r.profile.name[0]?.toUpperCase()}
                  </span>
                  <span className="min-w-0">
                    <span className="flex items-center gap-1.5">
                      <span className="truncate font-semibold" dir="auto">{r.profile.name}</span>
                      {r.profile.verified && <BadgeCheck size={16} className="shrink-0 text-trust" aria-label={t("verified")} />}
                    </span>
                    <span className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-soft">
                      <span className="inline-flex items-center gap-1"><BriefcaseBusiness size={14} /> {t("openJobs", { n: r.open_jobs })}</span>
                      <span className="inline-flex items-center gap-1"><LayoutList size={14} /> {t("liveListings", { n: r.live_listings })}</span>
                    </span>
                  </span>
                </Link>
                <div className="flex items-center gap-2">
                  <button type="button" className="btn-icon" disabled={busy === r.profile.id} onClick={() => void act(r, "PATCH")}
                          aria-pressed={r.notify} aria-label={r.notify ? t("notesOff") : t("notesOn")} title={r.notify ? t("notesOff") : t("notesOn")}>
                    {r.notify ? <Bell size={18} className="text-cobalt" /> : <BellOff size={18} />}
                  </button>
                  <button type="button" className="btn-outline" disabled={busy === r.profile.id} onClick={() => void act(r, "DELETE")}>
                    {t("unfollow")}
                  </button>
                </div>
              </li>
            );
          })}
        </ul>
      ) : (
        <div className="panel space-y-3 p-8 text-center">
          <p className="font-semibold">{t("emptyTitle")}</p>
          <p className="text-ink-soft">{t("empty")}</p>
          <Link href="/search" className="btn-primary inline-flex">{t("browse")}</Link>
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
