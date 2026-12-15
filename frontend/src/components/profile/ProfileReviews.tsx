import { BadgeCheck, Star } from "lucide-react";
import { getFormatter, getTranslations } from "next-intl/server";
import { api } from "@/lib/api";
import { pick } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

interface PublicReview {
  id: string; subject_role: string; overall: number; body: string | null; reply_body: string | null;
  created_at: string; reviewer_name: string | null; listing_title: string | null;
}
interface Summary { role: string; review_count: number; avg_overall: string | number; dimensions: Record<string, string | number>;
                    dimension_labels: Record<string, I18nLabel | null> }

/** Reviews from people who completed a deal with this account. Only real deals can leave one. */
export async function ProfileReviews({ handle, locale, name }: { handle: string; locale: string; name: string }) {
  const t = await getTranslations("reviews");
  const f = await getFormatter();
  const data = await api<{ items: PublicReview[]; summary: Summary[] }>(`/v1/profiles/${encodeURIComponent(handle)}/reviews`,
    { locale, query: { limit: 10 }, revalidate: 120 }).catch(() => null);
  if (!data || data.items.length === 0) return null;
  const total = data.summary.reduce((n, s) => n + s.review_count, 0);
  const avg = data.summary.reduce((n, s) => n + Number(s.avg_overall) * s.review_count, 0) / Math.max(total, 1);

  return (
    <section aria-labelledby="reviews-title" className="space-y-4">
      <div className="flex flex-wrap items-end gap-x-4 gap-y-1">
        <h2 id="reviews-title" className="text-2xl font-bold">{t("publicTitle")}</h2>
        <p className="flex items-center gap-1.5 font-semibold">
          <Star size={18} className="fill-signal text-signal" /> {avg.toFixed(1)}
          <span className="font-normal text-ink-soft">· {t("count", { count: total })}</span>
        </p>
        <p className="flex w-full items-center gap-1.5 text-xs text-ink-soft"><BadgeCheck size={14} className="text-trust" /> {t("onlyDeals", { name })}</p>
      </div>

      {data.summary.some((s) => Object.keys(s.dimensions).length) && (
        <div className="panel grid gap-x-8 gap-y-2 p-5 sm:grid-cols-2">
          {data.summary.flatMap((s) => Object.entries(s.dimensions).map(([k, v]) => (
            <div key={`${s.role}.${k}`} className="flex items-center gap-3 text-sm">
              <span className="w-40 shrink-0 truncate text-ink-soft">{s.dimension_labels[k] ? pick(s.dimension_labels[k]!, locale) : k}</span>
              <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-ink/10">
                <span className="block h-full rounded-full bg-signal" style={{ width: `${(Number(v) / 5) * 100}%` }} />
              </span>
              <span className="w-8 text-end font-semibold tabular-nums">{Number(v).toFixed(1)}</span>
            </div>
          )))}
        </div>
      )}

      <ul className="grid gap-4 sm:grid-cols-2">
        {data.items.map((r) => (
          <li key={r.id} className="panel space-y-2 p-5">
            <div className="flex items-center justify-between gap-2">
              <span className="flex gap-0.5" aria-label={t("starsLabel", { n: r.overall })}>
                {[1, 2, 3, 4, 5].map((n) => <Star key={n} size={15} className={n <= r.overall ? "fill-signal text-signal" : "text-ink/20"} />)}
              </span>
              <span className="text-xs text-ink-soft">{f.dateTime(new Date(r.created_at), { month: "short", year: "numeric" })}</span>
            </div>
            {r.body ? <p className="whitespace-pre-line text-sm" dir="auto">{r.body}</p> : null}
            <p className="text-xs text-ink-soft">
              {r.reviewer_name ?? t("someone")} · {t(`asRole.${r.subject_role}`)}{r.listing_title ? ` · ${r.listing_title}` : ""}
            </p>
            {r.reply_body ? (
              <p className="rounded-xl bg-ink/[0.04] p-3 text-sm" dir="auto"><b>{t("replyFrom", { name })}:</b> {r.reply_body}</p>
            ) : null}
          </li>
        ))}
      </ul>
    </section>
  );
}
