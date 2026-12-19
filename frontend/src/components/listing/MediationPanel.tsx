"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Handshake, Loader2, ShieldCheck } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState, type FormEvent } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { formatMoney, formatPercent } from "@/lib/format";
import type { MediationCase, MediationQuote } from "@/lib/types";

const ERRORS = new Set(["own_listing", "case_exists", "too_many_cases", "no_fee", "not_mediated", "listing_closed", "mediation_off"]);

/**
 * "Let VENDII mediate" on a home for sale or for a yearly lease. The fee and who pays it show before anything is
 * sent; the seller's side then accepts or declines, and a VENDII mediator takes the case from there.
 */
export function MediationPanel({ listingId, code }: { listingId: string; code: string }) {
  const t = useTranslations("mediation");
  const locale = useLocale();
  const router = useRouter();
  const qc = useQueryClient();
  const { session, ready } = useAuth();
  const [open, setOpen] = useState(false);
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const q = useQuery({
    queryKey: ["mediation-quote", listingId, Boolean(session)],
    queryFn: () => api<MediationQuote>(`/v1/listings/${listingId}/mediation`),
    enabled: ready,
    staleTime: 60_000,
  });
  const data = q.data;
  if (!data) return null;
  if (data.is_listing_side) {
    return (
      <Link href="/account/mediation" className="block text-center text-sm font-semibold text-cobalt hover:underline">
        {t("panel.ownerLink")}
      </Link>
    );
  }
  if (data.mine) {
    return (
      <div className="rounded-[var(--radius-card)] border border-line p-4 text-sm">
        <p className="inline-flex items-center gap-2 font-semibold"><Handshake size={18} className="text-cobalt" /> {t(`panel.mine.${data.mine.status}`)}</p>
        <Link href={`/account/mediation/${data.mine.id}`} className="mt-2 block font-semibold text-cobalt hover:underline">{t("panel.open")}</Link>
      </div>
    );
  }
  if (!data.available || !data.fee || !data.kind) return null;
  const fee = formatMoney({ amount: data.fee.amount, currency: data.fee.currency }, locale) ?? "";
  const share = data.fee.percent != null ? t("fee.percent", { percent: formatPercent(data.fee.percent, locale), kind: data.kind }) : null;
  const limits = [
    data.fee.min != null ? t("fee.floor", { amount: formatMoney({ amount: data.fee.min, currency: data.fee.currency }, locale) ?? "" }) : null,
    data.fee.max != null ? t("fee.cap", { amount: formatMoney({ amount: data.fee.max, currency: data.fee.currency }, locale) ?? "" }) : null,
  ].filter(Boolean).join(" · ");

  function toggle() {
    if (!session) return router.push({ pathname: "/login", query: { next: `/l/${code}` } });
    setOpen((v) => !v);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const c = await api<MediationCase>(`/v1/listings/${listingId}/mediation`, { method: "POST", body: { message: message.trim() || null } });
      await qc.invalidateQueries({ queryKey: ["mediation-quote", listingId] });
      router.push(`/account/mediation/${c.id}`);
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : undefined;
      const max = Number(err instanceof ApiError ? err.problem.details?.max ?? 0 : 0);
      setError(c && ERRORS.has(c) ? t(`errors.${c}`, { max }) : err instanceof ApiError ? err.problem.title : t("errors.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-3 rounded-[var(--radius-card)] border border-line p-4">
      <p className="flex items-center gap-2 font-semibold"><Handshake size={18} className="text-cobalt" /> {t(`panel.title.${data.kind}`)}</p>
      <p className="text-sm text-ink-soft">{t(`panel.what.${data.kind}`)}</p>
      <p className="text-sm">
        {share && <><span className="font-semibold">{share}</span> · </>}
        <span className="font-semibold tabular">{fee}</span> · {t(`fee.paidBy.${data.fee.paid_by}`)}
      </p>
      {share && <p className="text-xs text-ink-soft">{limits ? `${limits}. ` : ""}{t("fee.percentHint")}</p>}
      {data.fee.note && <p className="text-xs text-ink-soft" dir="auto">{data.fee.note}</p>}
      <p className="flex items-start gap-1.5 text-xs text-ink-soft"><ShieldCheck size={14} className="mt-0.5 shrink-0 text-trust" /> {t("promise")}</p>
      {!open
        ? <button type="button" className="btn w-full border border-line-strong" aria-expanded={open} onClick={toggle}>{t("panel.cta")}</button>
        : (
          <form onSubmit={submit} className="space-y-2">
            <label className="label" htmlFor="md-msg">{t("panel.message")}</label>
            <textarea id="md-msg" className="field min-h-20" maxLength={2000} value={message} onChange={(e) => setMessage(e.target.value)}
                      placeholder={t("panel.messageHint")} />
            <p className="text-xs text-ink-soft">{t("panel.after", { days: data.response_days })}</p>
            {error && <p role="alert" className="text-sm text-danger">{error}</p>}
            <div className="flex gap-2">
              <button className="btn-primary flex-1" disabled={busy}>
                {busy && <Loader2 size={16} className="animate-spin" />} {t("panel.send", { fee })}
              </button>
              <button type="button" className="btn btn-ghost" onClick={() => setOpen(false)}>{t("back")}</button>
            </div>
          </form>
        )}
    </div>
  );
}
