"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, Loader2, MessageSquareReply, Star, ThumbsDown, ThumbsUp } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { ProblemNote } from "@/components/billing/bits";
import { api } from "@/lib/api";
import { pick } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

type Side = "buyer" | "seller" | "broker";
interface Review {
  id: string; reviewer_account_id: string; subject_account_id: string; subject_role: Side; overall: number;
  dimensions: Record<string, number>; body: string | null; status: "pending" | "published" | "hidden" | "removed";
  publish_after: string | null; reply_body: string | null; replied_at: string | null; created_at: string;
}
interface Target {
  subject_role: Side; subject_account_id: string; subject_name: string | null;
  dimensions: { key: string; label_i18n: I18nLabel }[]; mine: Review | null; they_reviewed_you: boolean;
}
interface DealReviewsView {
  deal_id: string; code: string; side: Side; open: boolean; window_days: number; completed_at: string | null;
  outcome: "completed" | "cancelled" | "disputed" | "expired" | null; done_by: Side[]; targets: Target[]; received: Review[];
}

/** Closing a deal (both sides say whether it happened) and the double-blind reviews that follow. */
export function DealReviews({ dealId, counterpartName }: { dealId: string; counterpartName: string }) {
  const t = useTranslations("reviews");
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["deal-reviews", dealId], queryFn: () => api<DealReviewsView>(`/v1/deals/${dealId}/reviews`),
                       refetchInterval: 20_000 });
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["deal-reviews", dealId] });
  const v = q.data;
  if (!v) return q.isLoading ? <div className="skeleton h-28 rounded-[var(--radius-card)]" /> : <ProblemNote error={q.error} fallback={t("error")} />;

  async function outcome(done: boolean) {
    if (!done && !window.confirm(t("fellThroughConfirm"))) return;
    setBusy(done ? "done" : "no");
    setError(null);
    try {
      await api(`/v1/deals/${dealId}/outcome`, { method: "POST", body: { done } });
      await refresh();
      void qc.invalidateQueries({ queryKey: ["negotiations"] });
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  }

  if (v.outcome === null) {
    const iSaid = v.done_by.includes(v.side);
    const theySaid = v.done_by.some((s) => s !== v.side);
    return (
      <div className="appear panel space-y-3 p-5">
        <p className="font-bold">{t("happenedTitle")}</p>
        <p className="text-sm text-ink-soft">{theySaid ? t("theySaidDone", { name: counterpartName }) : t("happenedBody")}</p>
        {iSaid ? (
          <p className="flex items-center gap-2 rounded-xl bg-ink/[0.04] p-3 text-sm"><Clock size={16} className="text-ink-soft" /> {t("waitingConfirm", { name: counterpartName })}</p>
        ) : (
          <button type="button" className="btn-primary w-full" disabled={busy !== null} onClick={() => outcome(true)}>
            {busy === "done" ? <Loader2 size={16} className="animate-spin" /> : <ThumbsUp size={16} />} {t("yesDone")}
          </button>
        )}
        <button type="button" className="btn-ghost w-full text-sm" disabled={busy !== null} onClick={() => outcome(false)}>
          <ThumbsDown size={15} /> {t("fellThrough")}
        </button>
        <ProblemNote error={error} fallback={t("error")} />
      </div>
    );
  }
  if (v.outcome !== "completed") {
    return <p className="panel p-4 text-sm text-ink-soft">{t("closedNoReview")}</p>;
  }

  return (
    <div className="space-y-4">
      <div className="appear panel space-y-1 border-trust/40 bg-trust-tint p-5">
        <p className="flex items-center gap-2 font-bold text-trust"><CheckCircle2 size={19} /> {t("completedTitle")}</p>
        <p className="text-sm text-ink-soft">{v.open ? t("completedBody", { days: v.window_days }) : t("windowClosed")}</p>
      </div>
      {v.targets.map((target) => (
        <ReviewCard key={target.subject_role} dealId={dealId} target={target} canWrite={v.open} onDone={refresh} />
      ))}
      {v.received.map((r) => <ReceivedReview key={r.id} review={r} onDone={refresh} />)}
    </div>
  );
}

function Stars({ value, onChange, size = 26, label }: { value: number; onChange?: (n: number) => void; size?: number; label: string }) {
  const [hover, setHover] = useState(0);
  const shown = hover || value;
  return (
    <div className="flex gap-0.5" role={onChange ? "radiogroup" : "img"} aria-label={label} onMouseLeave={() => setHover(0)}>
      {[1, 2, 3, 4, 5].map((n) => {
        const star = <Star size={size} className={n <= shown ? "fill-signal text-signal" : "text-ink/20"} />;
        return onChange ? (
          <button key={n} type="button" role="radio" aria-checked={value === n} aria-label={`${n}`} onMouseEnter={() => setHover(n)}
                  onClick={() => onChange(n)} className="rounded transition hover:scale-110">{star}</button>
        ) : <span key={n}>{star}</span>;
      })}
    </div>
  );
}

function ReviewCard({ dealId, target, canWrite, onDone }: { dealId: string; target: Target; canWrite: boolean; onDone(): void }) {
  const t = useTranslations("reviews");
  const locale = useLocale();
  const f = useFormatter();
  const [overall, setOverall] = useState(0);
  const [dims, setDims] = useState<Record<string, number>>({});
  const [body, setBody] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const who = target.subject_name ?? t(`role.${target.subject_role}`);
  const mine = target.mine;

  if (mine) {
    return (
      <div className="panel space-y-2 p-5">
        <p className="text-sm font-semibold">{t("yourReviewOf", { name: who })}</p>
        <Stars value={mine.overall} size={18} label={t("overall")} />
        {mine.body ? <p className="whitespace-pre-line text-sm">{mine.body}</p> : null}
        {mine.status === "pending" ? (
          <p className="flex items-start gap-2 text-xs text-ink-soft"><Clock size={14} className="mt-0.5 shrink-0" />
            {t("pendingNote", { name: who, date: mine.publish_after ? f.dateTime(new Date(mine.publish_after), { dateStyle: "medium" }) : "—" })}
          </p>
        ) : <p className="text-xs text-trust">{t("publishedNote")}</p>}
      </div>
    );
  }
  if (!canWrite) return null;

  async function send() {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/deals/${dealId}/reviews`, { method: "POST",
        body: { subject_role: target.subject_role, overall, dimensions: dims, body: body.trim() || null } });
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="appear panel space-y-4 p-5 ring-2 ring-signal/50">
      <div>
        <p className="font-bold">{t("rateTitle", { name: who })}</p>
        <p className="text-xs text-ink-soft">{target.they_reviewed_you ? t("theyReviewed", { name: who }) : t("blindNote")}</p>
      </div>
      <Stars value={overall} onChange={setOverall} label={t("overall")} />
      {target.dimensions.length > 0 && overall > 0 && (
        <div className="space-y-2">
          {target.dimensions.map((d) => (
            <div key={d.key} className="flex items-center justify-between gap-3">
              <span className="text-sm">{pick(d.label_i18n, locale)}</span>
              <Stars value={dims[d.key] ?? 0} size={18} label={pick(d.label_i18n, locale)}
                     onChange={(n) => setDims((x) => ({ ...x, [d.key]: n }))} />
            </div>
          ))}
        </div>
      )}
      {overall > 0 && (
        <textarea className="field min-h-24 w-full" maxLength={2000} value={body} onChange={(e) => setBody(e.target.value)}
                  placeholder={t("bodyHint")} />
      )}
      <ProblemNote error={error} fallback={t("error")} />
      <button type="button" className="btn-primary w-full" disabled={!overall || busy} onClick={send}>
        {busy ? <Loader2 size={16} className="animate-spin" /> : <Star size={16} />} {t("send")}
      </button>
    </div>
  );
}

function ReceivedReview({ review, onDone }: { review: Review; onDone(): void }) {
  const t = useTranslations("reviews");
  const [text, setText] = useState("");
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<unknown>(null);
  async function send() {
    setError(null);
    try {
      await api(`/v1/reviews/${review.id}/reply`, { method: "POST", body: { body: text.trim() } });
      onDone();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <div className="panel space-y-2 p-5">
      <p className="text-sm font-semibold">{t("theirReview")}</p>
      <Stars value={review.overall} size={18} label={t("overall")} />
      {review.body ? <p className="whitespace-pre-line text-sm">{review.body}</p> : null}
      {review.reply_body ? (
        <p className="rounded-xl bg-ink/[0.04] p-3 text-sm"><b>{t("yourReply")}:</b> {review.reply_body}</p>
      ) : open ? (
        <div className="space-y-2">
          <textarea className="field min-h-20 w-full" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
          <ProblemNote error={error} fallback={t("error")} />
          <button type="button" className="btn-primary" disabled={!text.trim()} onClick={send}>{t("postReply")}</button>
        </div>
      ) : (
        <button type="button" className="btn-ghost text-sm" onClick={() => setOpen(true)}><MessageSquareReply size={15} /> {t("reply")}</button>
      )}
    </div>
  );
}
