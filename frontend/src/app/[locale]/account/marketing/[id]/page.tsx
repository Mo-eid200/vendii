"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, Clock, ExternalLink } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { OrderThread, StatusBadge, type MarketingOrder } from "@/components/marketing/parts";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";

export default function MarketingOrderPage() {
  return <Suspense fallback={<div className="skeleton h-64" />}><Order /></Suspense>;
}

function Order() {
  const t = useTranslations("marketing");
  const te = useTranslations("errors");
  const locale = useLocale();
  const f = useFormatter();
  const qc = useQueryClient();
  const sp = useSearchParams();
  const { id } = useParams<{ id: string }>();
  const q = useQuery({ queryKey: ["mk-order", id], queryFn: () => api<MarketingOrder>(`/v1/marketing/orders/${id}`), refetchInterval: 20_000 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const o = q.data;

  async function payTest() {
    setBusy(true); setError(null);
    try {
      await api(`/v1/marketing/orders/${id}/pay-test`, { method: "POST", body: {} });
      await qc.invalidateQueries({ queryKey: ["mk-order", id] });
    } catch (e) {
      const code = e instanceof ApiError ? (e.problem.code ?? "") : "";
      setError(code && te.has(code) ? te(code) : e instanceof ApiError ? e.problem.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  if (q.isError) return <p className="panel p-8 text-center text-ink-soft">404</p>;
  if (!o) return <div className="space-y-4"><div className="skeleton h-24" /><div className="skeleton h-80" /></div>;
  const date = (iso: string | null) => (iso ? f.dateTime(new Date(iso), { dateStyle: "medium", timeStyle: "short" }) : "");

  return (
    <div className="space-y-5">
      <Link href="/account/marketing" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-cobalt"><ArrowLeft size={15} className="rtl:-scale-x-100" /> {t("orders")}</Link>
      <header className="panel flex flex-wrap items-center gap-4 p-5">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><StatusBadge status={o.status} /><span className="text-xs text-ink-faint">{t(`kind.${o.kind}`)} · {o.public_code}</span></div>
          <h1 className="mt-1 text-2xl font-bold">{o.placement_key ?? o.service_key ?? t("kind.inquiry")}</h1>
          {o.starts_at && o.ends_at && <p className="text-sm text-ink-soft">{t("runs", { start: date(o.starts_at), end: date(o.ends_at) })}</p>}
          {o.due_at && ["in_design", "in_progress"].includes(o.status) && (
            <p className="mt-1 inline-flex items-center gap-1.5 text-sm text-cobalt"><Clock size={14} /> {t("dueBy", { date: date(o.due_at) })}</p>
          )}
        </div>
        {o.total > 0 && <p className="text-2xl font-bold tabular">{formatMoney({ amount: o.total, currency: o.currency }, locale)}</p>}
        {o.status === "pending_payment" && (
          <button type="button" className="btn-primary" disabled={busy} onClick={() => void payTest()}>{t("payTest")}</button>
        )}
      </header>
      {(sp.get("paid") || o.paid_at) && o.status !== "pending_payment" && o.kind !== "inquiry" && (
        <p className="inline-flex items-center gap-2 rounded-lg bg-trust-tint px-3 py-2 text-sm text-trust"><CheckCircle2 size={16} /> {t("paid")}</p>
      )}
      {error && <p className="rounded-lg bg-danger-tint px-3 py-2 text-sm text-danger" role="alert">{error}</p>}
      {o.deliverable_url && (
        <a href={o.deliverable_url} target="_blank" rel="noopener noreferrer" className="panel flex items-center gap-2 p-4 font-semibold text-cobalt">
          <ExternalLink size={16} /> {t("result")}: <span className="truncate" dir="ltr">{o.deliverable_url}</span>
        </a>
      )}
      <OrderThread messages={o.messages ?? []} side="customer" onSend={async (body, assetId) => {
        await api(`/v1/marketing/orders/${id}/messages`, { method: "POST", body: { body, asset_id: assetId } });
        await qc.invalidateQueries({ queryKey: ["mk-order", id] });
      }} />
    </div>
  );
}
