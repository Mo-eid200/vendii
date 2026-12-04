"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Check, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Badge, ConfirmDialog, useToast } from "@/components/admin/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, pick, relativeTime } from "@/lib/format";
import type { I18nLabel } from "@/lib/types";

const MEDIA_URL = process.env.NEXT_PUBLIC_MEDIA_URL ?? "http://localhost:9000/vendii-media";

interface Item {
  _key: string; id: string; public_code: string; title: string; description: string; status: string; created_at: string;
  price_amount: number | null; price_currency: string | null; transaction_type: string; attributes: Record<string, unknown>;
  risk_level: string | null; quality_score: number | null; category_name: I18nLabel; location_name: I18nLabel | null;
  seller_name: string; seller_since: string; seller_rejections: number; seller_negative_signals: number;
  photos: string[] | null; open_reports: number;
}

export default function Moderation() {
  const t = useTranslations("admin");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: ["admin-queue"], queryFn: () => api<Item[]>("/v1/admin/moderation/queue"), refetchInterval: 30_000 });
  const [rejecting, setRejecting] = useState<Item | null>(null);

  async function act(item: Item, action: "approve" | "reject" | "takedown", reason?: string) {
    try {
      await api(`/v1/admin/r/listings/${item._key}/actions/${action}`, { method: "POST", body: { reason } });
      toast(`${item.public_code}: ${action}`);
      await qc.invalidateQueries({ queryKey: ["admin-queue"] });
      await qc.invalidateQueries({ queryKey: ["admin-dashboard"] });
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : "error", "error");
    }
  }

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold">{t("moderation")}</h1>
      {queue.data?.length === 0 && <div className="card p-10 text-center text-lg">{t("noPending")}</div>}
      {queue.data?.map((item) => {
        const warn = item.seller_rejections > 0 || item.seller_negative_signals > 0 || item.open_reports > 0 || item.risk_level === "high";
        return (
          <article key={item.id} className={`card overflow-hidden ${warn ? "ring-2 ring-sun" : ""}`}>
            <div className="grid gap-4 p-4 md:grid-cols-[260px_1fr]">
              <div className="grid grid-cols-3 gap-1">
                {(item.photos ?? []).slice(0, 6).map((p) => (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img key={p} src={`${MEDIA_URL}/${p}`} alt="" className="aspect-square w-full rounded-md object-cover" />
                ))}
                {!item.photos?.length && <div className="col-span-3 aspect-[4/3] rounded-md bg-black/5" />}
              </div>
              <div className="min-w-0 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={item.status === "pending_review" ? "warn" : "danger"}>{item.status}</Badge>
                  <Badge>{pick(item.category_name, locale)}</Badge>
                  <Badge>{item.transaction_type}</Badge>
                  {item.open_reports > 0 && <Badge tone="danger">{item.open_reports} {t("reports")}</Badge>}
                  <span className="text-xs text-ink-faint">{relativeTime(item.created_at, locale)}</span>
                </div>
                <Link href={`/l/${item.public_code}`} className="block text-lg font-bold hover:text-brand">{item.title}</Link>
                <p className="font-semibold">{formatMoney({ amount: item.price_amount, currency: item.price_currency }, locale) ?? "—"}
                  {item.location_name && <span className="font-normal text-ink-soft"> · {pick(item.location_name, locale)}</span>}</p>
                <p className="line-clamp-3 text-sm text-ink-soft">{item.description}</p>
                <p className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-medium">{item.seller_name}</span>
                  <span className="text-ink-faint">{t("sellerSince", { date: item.seller_since.slice(0, 10) })}</span>
                  {warn && (
                    <span className="inline-flex items-center gap-1 text-danger">
                      <AlertTriangle size={14} /> {item.seller_rejections} / {item.seller_negative_signals}
                    </span>
                  )}
                </p>
                <code className="block max-h-16 overflow-hidden text-xs text-ink-faint" dir="ltr">{JSON.stringify(item.attributes)}</code>
              </div>
            </div>
            <footer className="flex justify-end gap-2 border-t border-line bg-black/[0.02] px-4 py-3">
              <button className="btn-ghost text-danger" onClick={() => setRejecting(item)}><X size={16} /> {t("reject")}</button>
              {item.status === "pending_review" && (
                <button className="btn-primary" onClick={() => void act(item, "approve")}><Check size={16} /> {t("approve")}</button>
              )}
            </footer>
          </article>
        );
      })}
      <ConfirmDialog open={rejecting !== null} title={t("reject")} confirmLabel={t("reject")} cancelLabel={t("cancel")} danger
                     askReason reasonLabel={t("reason")}
                     onConfirm={(r) => { const it = rejecting!; setRejecting(null); void act(it, it.status === "pending_review" ? "reject" : "takedown", r); }}
                     onClose={() => setRejecting(null)} />
    </div>
  );
}
