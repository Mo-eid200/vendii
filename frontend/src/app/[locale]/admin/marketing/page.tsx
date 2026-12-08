"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Clock, ExternalLink } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { ArtworkDrop, OrderThread, StatusBadge, type MarketingOrder } from "@/components/marketing/parts";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";

const FILTERS = [undefined, "open", "in_design", "in_progress", "pending_payment", "live", "delivered", "ended"] as const;

export default function MarketingDeskPage() {
  return <Suspense fallback={<div className="skeleton h-64" />}><Desk /></Suspense>;
}

function Desk() {
  const t = useTranslations("marketing");
  const locale = useLocale();
  const f = useFormatter();
  const sp = useSearchParams();
  const [filter, setFilter] = useState<(typeof FILTERS)[number]>(undefined);
  const [openId, setOpenId] = useState<string | null>(sp.get("order"));
  const list = useQuery({ queryKey: ["mk-desk", filter], queryFn: () => api<MarketingOrder[]>("/v1/admin/marketing/orders", { query: { status: filter } }),
                          refetchInterval: 30_000 });

  return (
    <div className="space-y-4">
      <h1 className="text-[26px] font-bold">{t("desk.title")}</h1>
      <div className="scroller">
        {FILTERS.map((k) => (
          <button key={k ?? "all"} className={`chip shrink-0 ${filter === k ? "chip-on" : ""}`} onClick={() => setFilter(k)}>
            {k ? t(`status.${k}`) : t("desk.all")}
          </button>
        ))}
      </div>
      <div className="grid gap-4 xl:grid-cols-[minmax(320px,420px)_1fr]">
        <ul className="space-y-2">
          {list.isLoading && <div className="skeleton h-24" />}
          {list.data?.map((o) => (
            <li key={o.id}>
              <button type="button" onClick={() => setOpenId(o.id)}
                      className={`panel w-full p-3 text-start transition ${openId === o.id ? "ring-2 ring-cobalt" : "hover:shadow-[var(--shadow-float)]"}`}>
                <div className="flex flex-wrap items-center gap-2">
                  <StatusBadge status={o.status} />
                  <span className="text-xs text-ink-faint">{t(`kind.${o.kind}`)} · {o.public_code}</span>
                  {o.staff_unread > 0 && <span className="badge h-5 bg-cobalt px-2 text-[11px] text-on-cobalt">{t("desk.unread", { n: o.staff_unread })}</span>}
                </div>
                <p className="mt-1 font-semibold">{o.business}</p>
                <p className="truncate text-sm text-ink-soft">{o.placement_key ?? o.service_key ?? o.brief}</p>
                <div className="mt-1 flex justify-between text-xs text-ink-faint">
                  {o.due_at ? <span className="inline-flex items-center gap-1"><Clock size={12} /> {f.relativeTime(new Date(o.due_at))}</span> : <span />}
                  {o.total > 0 && <span className="tabular">{formatMoney({ amount: o.total, currency: o.currency }, locale)}</span>}
                </div>
              </button>
            </li>
          ))}
        </ul>
        {openId ? <DeskOrder id={openId} /> : <div className="panel hidden p-10 text-center text-ink-faint xl:block">{t("desk.open")}</div>}
      </div>
    </div>
  );
}

function DeskOrder({ id }: { id: string }) {
  const t = useTranslations("marketing");
  const f = useFormatter();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["mk-desk-order", id], queryFn: () => api<MarketingOrder & { business: string }>(`/v1/admin/marketing/orders/${id}`),
                       refetchInterval: 20_000 });
  const [desktop, setDesktop] = useState<{ id: string; url: string } | null>(null);
  const [mobile, setMobile] = useState<{ id: string; url: string } | null>(null);
  const [link, setLink] = useState("");
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const o = q.data;
  if (!o) return <div className="skeleton h-80" />;
  const refresh = async () => {
    await qc.invalidateQueries({ queryKey: ["mk-desk-order", id] });
    await qc.invalidateQueries({ queryKey: ["mk-desk"] });
  };

  async function deliver() {
    setBusy(true); setError(null);
    try {
      await api(`/v1/admin/marketing/orders/${id}/deliver`, { method: "POST", body: o!.status === "in_design"
        ? { desktop_asset_id: desktop?.id, mobile_asset_id: mobile?.id ?? null, note: note.trim() || null }
        : { deliverable_url: link.trim() || null, note: note.trim() || null } });
      setDesktop(null); setMobile(null); setLink(""); setNote("");
      await refresh();
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <header className="panel space-y-2 p-5">
        <div className="flex flex-wrap items-center gap-2"><StatusBadge status={o.status} /><span className="text-xs text-ink-faint">{o.public_code}</span></div>
        <h2 className="text-xl font-bold">{o.business}</h2>
        <p className="text-sm text-ink-soft">{t(`kind.${o.kind}`)} · {o.placement_key ?? o.service_key ?? "—"}{o.with_design ? ` · ${t("designTitle")}` : ""}</p>
        {o.link_url && <p className="text-sm" dir="ltr"><ExternalLink size={13} className="inline" /> {o.link_url}</p>}
        {o.due_at && <p className="text-sm text-cobalt">{t("desk.due")}: {f.dateTime(new Date(o.due_at), { dateStyle: "medium", timeStyle: "short" })}</p>}
      </header>
      {["in_design", "in_progress"].includes(o.status) && (
        <section className="panel space-y-3 p-5">
          <h3 className="font-semibold">{t("desk.deliverTitle")}</h3>
          <p className="text-sm text-ink-soft">{o.status === "in_design" ? t("desk.deliverBanner") : t("desk.deliverService")}</p>
          {o.status === "in_design" ? (
            <div className="grid gap-3 sm:grid-cols-[2fr_1fr]">
              <ArtworkDrop label={t("desktop")} ratio="6 / 1" value={desktop} onChange={setDesktop} />
              <ArtworkDrop label={t("mobile")} ratio="9 / 5" value={mobile} onChange={setMobile} />
            </div>
          ) : (
            <input className="field" dir="ltr" value={link} placeholder={t("desk.resultLink")} onChange={(e) => setLink(e.target.value)} />
          )}
          <textarea className="field min-h-20" value={note} placeholder={t("desk.note")} onChange={(e) => setNote(e.target.value)} />
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <button type="button" className="btn-primary" disabled={busy || (o.status === "in_design" && !desktop)} onClick={() => void deliver()}>{t("desk.deliver")}</button>
        </section>
      )}
      <OrderThread messages={o.messages ?? []} side="staff" onSend={async (body, assetId) => {
        await api(`/v1/admin/marketing/orders/${id}/messages`, { method: "POST", body: { body, asset_id: assetId } });
        await refresh();
      }} />
    </div>
  );
}
