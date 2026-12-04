"use client";

import { useQuery } from "@tanstack/react-query";
import { Lightbulb, Wand2 } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/format";
import type { AssistResult } from "@/lib/types";

export interface Draft {
  category_id: string;
  transaction_type: string | null;
  title: string;
  description: string;
  attributes: Record<string, unknown>;
  price_amount: number | null;
  price_currency: string;
  location_id: string | null;
  photos: number;
}

/** Live coaching while the seller types: what's missing, wording fixes, and where the price sits. */
export function AssistantPanel({ draft, onTitle, onDescription }: { draft: Draft; onTitle(v: string): void; onDescription(v: string): void }) {
  const t = useTranslations("assist");
  const ti = useTranslations("insight");
  const locale = useLocale();
  const [debounced, setDebounced] = useState(draft);
  useEffect(() => {
    const h = setTimeout(() => setDebounced(draft), 700);
    return () => clearTimeout(h);
  }, [draft]);
  const q = useQuery({
    queryKey: ["assist-draft", debounced],
    queryFn: () => api<AssistResult>("/v1/listings/assist", { method: "POST", body: debounced }),
    placeholderData: (prev) => prev,
    staleTime: 30_000,
  });
  const a = q.data;
  if (!a) return <div className="skeleton h-64" />;
  const ring = a.quality >= 80 ? "var(--color-trust)" : a.quality >= 55 ? "var(--color-cobalt)" : "var(--color-danger)";
  const pi = a.price_insight;
  return (
    <aside className="panel space-y-5 p-5" aria-live="polite">
      <div className="flex items-center gap-4">
        <div className="relative h-14 w-14 shrink-0">
          <svg viewBox="0 0 36 36" className="h-full w-full -rotate-90" aria-hidden>
            <circle cx="18" cy="18" r="15.5" fill="none" stroke="var(--color-line)" strokeWidth="4" />
            <circle cx="18" cy="18" r="15.5" fill="none" stroke={ring} strokeWidth="4" strokeLinecap="round" strokeDasharray={`${(a.quality / 100) * 97.4} 97.4`} />
          </svg>
          <span className="absolute inset-0 flex items-center justify-center text-sm font-bold tabular">{a.quality}</span>
        </div>
        <div>
          <p className="font-bold">{t("title")}</p>
          <p className="text-sm text-ink-soft">{t("subtitle")}</p>
        </div>
      </div>

      {a.tips.length > 0 ? (
        <ul className="space-y-2 text-sm">
          {a.tips.slice(0, 7).map((tip, i) => (
            <li key={i} className="flex gap-2">
              <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${tip.severity === "block" ? "bg-danger" : tip.severity === "warn" ? "bg-signal" : "bg-line-strong"}`} aria-hidden />
              <span>{t(`tips.${tip.code}`, { label: tip.label ?? "", have: tip.have ?? 0, recommended: tip.recommended ?? 0 })}</span>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-trust">{t("perfect")}</p>}

      {a.suggested_title && a.suggested_title !== draft.title && (
        <div className="rounded-[var(--radius-control)] bg-canvas p-3">
          <p className="text-xs text-ink-soft">{t("titleIdea")}</p>
          <p className="mt-1 font-medium" dir="auto">{a.suggested_title}</p>
          <button type="button" className="chip mt-2 h-8" onClick={() => onTitle(a.suggested_title)}><Wand2 size={14} /> {t("use")}</button>
        </div>
      )}
      {a.suggested_description && draft.description.length < 80 && (
        <div className="rounded-[var(--radius-control)] bg-canvas p-3">
          <p className="text-xs text-ink-soft">{t("descriptionIdea")}</p>
          <p className="mt-1 line-clamp-4 whitespace-pre-line text-sm" dir="auto">{a.suggested_description}</p>
          <button type="button" className="chip mt-2 h-8" onClick={() => onDescription(a.suggested_description)}><Wand2 size={14} /> {t("use")}</button>
        </div>
      )}

      {pi && (
        <div className="border-t border-line pt-4">
          <p className="flex items-center gap-2 font-semibold"><Lightbulb size={16} /> {ti("title")}</p>
          <p className="mt-1 text-sm text-ink-soft">
            {ti("rangeLine", {
              low: formatMoney({ amount: pi.p25, currency: pi.currency }, locale) ?? "",
              high: formatMoney({ amount: pi.p75, currency: pi.currency }, locale) ?? "",
              unit: pi.basis === "per_m2" ? " /m²" : "",
              count: pi.count,
            })}
          </p>
          {pi.estimate && (
            <p className="mt-1 text-sm">{ti("estimate", { amount: formatMoney({ amount: pi.estimate.mid, currency: pi.currency }, locale) ?? "" })}</p>
          )}
          {pi.position && <p className={`mt-1 text-sm font-semibold ${pi.position === "fair" ? "text-trust" : "text-ink"}`}>{ti(`position.${pi.position}`)}</p>}
        </div>
      )}

      {a.photo_checklist.length > 0 && draft.photos < 8 && (
        <div className="border-t border-line pt-4">
          <p className="font-semibold">{t("photoChecklist")}</p>
          <ul className="mt-2 flex flex-wrap gap-1.5">{a.photo_checklist.map((p) => <li key={p} className="badge-quiet">{t(`shots.${p}`)}</li>)}</ul>
        </div>
      )}
    </aside>
  );
}
