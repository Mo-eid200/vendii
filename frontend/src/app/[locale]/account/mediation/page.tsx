"use client";

import { useQuery } from "@tanstack/react-query";
import { Handshake } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { TONE } from "@/components/mediation/CaseView";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { relativeTime } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { MediationCase } from "@/lib/types";

/** Mediation cases I asked for, and the ones on homes I sell, let or manage. */
export default function MediationList() {
  const t = useTranslations("mediation");
  const locale = useLocale();
  const [scope, setScope] = useState<"open" | "past">("open");
  const q = useQuery({
    queryKey: ["mediation", scope],
    queryFn: () => api<{ items: MediationCase[] }>("/v1/me/mediation", { query: { scope } }),
    refetchInterval: scope === "open" ? 30_000 : false,
  });

  return (
    <div className="space-y-5">
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-cobalt text-on-cobalt"><Handshake size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("page.title")}</h1>
          <p className="text-ink-soft">{t("page.subtitle")}</p>
        </div>
      </div>
      <div className="flex gap-2">
        {(["open", "past"] as const).map((s) => (
          <button key={s} className={`chip h-9 ${scope === s ? "chip-on" : ""}`} aria-pressed={scope === s} onClick={() => setScope(s)}>
            {t(`page.${s}`)}
          </button>
        ))}
      </div>
      {q.isLoading && <div className="skeleton h-32" />}
      {q.data?.items.length === 0 && (
        <div className="panel p-8 text-center">
          <p className="font-semibold">{t(scope === "open" ? "page.emptyOpen" : "page.emptyPast")}</p>
          <p className="mt-1 text-sm text-ink-soft">{t("page.howTo")}</p>
        </div>
      )}
      <ul className="space-y-3">
        {q.data?.items.map((c) => {
          const cover = mediaUrl(c.listing.cover_key);
          return (
            <li key={c.id}>
              <Link href={`/account/mediation/${c.id}`} className="panel flex gap-4 p-4 hover:border-line-strong">
                {cover
                  // eslint-disable-next-line @next/next/no-img-element
                  ? <img src={cover} alt="" className="h-16 w-24 shrink-0 rounded-md object-cover" />
                  : <div className="h-16 w-24 shrink-0 rounded-md bg-ink/5" />}
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONE[c.status]}`}>{t(`status.${c.status}`)}</span>
                    {c.status === "active" && <span className="text-xs text-ink-soft">{t(`stage.${c.stage}`)}</span>}
                    {c.unread && <span className="h-2 w-2 rounded-full bg-cobalt" aria-label={t("page.unread")} />}
                  </div>
                  <p className="mt-1 truncate font-semibold" dir="auto">{c.listing.title}</p>
                  <p className="text-xs text-ink-faint">
                    {t(`page.as.${c.side}`, { kind: c.kind })} · {t("caseCode", { code: c.code })} · {relativeTime(c.last_message_at, locale)}
                  </p>
                </div>
              </Link>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
