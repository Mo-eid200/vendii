"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { CaseView, TONE } from "@/components/mediation/CaseView";
import { useRouter } from "@/i18n/routing";
import { api } from "@/lib/api";
import { formatMoney, relativeTime } from "@/lib/format";
import type { MediationCase } from "@/lib/types";

type Status = "requested" | "active" | "closed" | "all";
type Who = "all" | "mine" | "unassigned";
interface Desk {
  cases: MediationCase[];
  counts: { requested?: number; active?: number; unassigned?: number; mine?: number; fee_due?: number };
}

export default function MediationDeskPage() {
  return <Suspense fallback={<div className="skeleton h-40" />}><MediationDesk /></Suspense>;
}

/**
 * The mediators' desk: new requests and cases under way, newest messages first. A case opens beside the list with
 * the conversation, the papers and the tools to move it along. VENDII never takes the property money here.
 */
function MediationDesk() {
  const t = useTranslations("mediation");
  const locale = useLocale();
  const params = useSearchParams();
  const router = useRouter();
  const qc = useQueryClient();
  const open = params.get("case");
  const [status, setStatus] = useState<Status>("active");
  const [who, setWho] = useState<Who>("all");
  const [q, setQ] = useState("");

  const list = useQuery({
    queryKey: ["admin-mediation", status, who, q],
    queryFn: () => api<Desk>("/v1/admin/mediation", { query: { status, who, q: q.trim() || undefined } }),
    refetchInterval: 30_000,
  });
  const one = useQuery({
    queryKey: ["admin-mediation-case", open],
    queryFn: () => api<MediationCase>(`/v1/admin/mediation/${open}`),
    enabled: Boolean(open),
    refetchInterval: (query) => (query.state.data && ["requested", "active"].includes(query.state.data.status) ? 15_000 : false),
    retry: false,
  });
  const select = (id: string | null) => router.replace(id ? { pathname: "/admin/mediation", query: { case: id } } : "/admin/mediation");
  const counts = list.data?.counts ?? {};

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold">{t("desk.title")}</h1>
      <p className="max-w-2xl text-sm text-ink-soft">{t("desk.intro")}</p>
      <div className="flex flex-wrap gap-3 text-sm">
        {(["requested", "active", "unassigned", "mine", "fee_due"] as const).map((k) => (
          <span key={k} className="rounded-md border border-line px-3 py-1.5"><b className="tabular">{counts[k] ?? 0}</b> {t(`desk.count.${k}`)}</span>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {(["requested", "active", "closed", "all"] as const).map((s) => (
          <button key={s} className={`chip h-8 ${status === s ? "chip-on" : ""}`} aria-pressed={status === s} onClick={() => setStatus(s)}>
            {t(`desk.tab.${s}`)}
          </button>
        ))}
        <span className="mx-1 h-6 w-px bg-line" />
        {(["all", "mine", "unassigned"] as const).map((w) => (
          <button key={w} className={`chip h-8 ${who === w ? "chip-on" : ""}`} aria-pressed={who === w} onClick={() => setWho(w)}>
            {t(`desk.who.${w}`)}
          </button>
        ))}
        <input className="field ms-auto h-9 w-56" placeholder={t("desk.search")} aria-label={t("desk.search")} value={q}
               onChange={(e) => setQ(e.target.value)} />
      </div>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,360px)_1fr]">
        <div className="space-y-2">
          {list.isLoading && <div className="skeleton h-32" />}
          {list.data?.cases.length === 0 && <div className="card p-8 text-center">{t("desk.empty")}</div>}
          {list.data?.cases.map((c) => (
            <button key={c.id} onClick={() => select(c.id)} aria-current={open === c.id ? "true" : undefined}
                    className={`card block w-full p-3 text-start ${open === c.id ? "ring-2 ring-cobalt" : ""}`}>
              <div className="flex flex-wrap items-center gap-2">
                <span className={`rounded-full px-2 py-0.5 text-xs font-semibold ${TONE[c.status]}`}>{t(`status.${c.status}`)}</span>
                {c.status === "active" && <span className="text-xs text-ink-soft">{t(`stage.${c.stage}`)}</span>}
                {c.unread && <span className="h-2 w-2 rounded-full bg-cobalt" aria-label={t("page.unread")} />}
                <span className="ms-auto text-xs text-ink-faint">{relativeTime(c.last_message_at, locale)}</span>
              </div>
              <p className="mt-1 truncate font-semibold" dir="auto">{c.listing.title}</p>
              <p className="truncate text-xs text-ink-soft">
                {c.code} · {t(`kind.${c.kind}`)} · {formatMoney({ amount: c.fee.amount, currency: c.fee.currency }, locale)} ·{" "}
                {c.mediator?.name ?? t("party.notYet")}
              </p>
            </button>
          ))}
        </div>
        <div>
          {!open && <div className="card p-10 text-center text-ink-soft">{t("desk.pick")}</div>}
          {open && one.isLoading && <div className="skeleton h-64" />}
          {open && one.isError && <div className="card p-10 text-center">{t("page.notFound")}</div>}
          {one.data && open && (
            <div className="card p-4 sm:p-6">
              <CaseView data={one.data} base={`/v1/admin/mediation/${open}`} onChange={(c) => {
                qc.setQueryData(["admin-mediation-case", open], { ...c, staff: c.staff ?? one.data?.staff });
                void qc.invalidateQueries({ queryKey: ["admin-mediation"] });
              }} />
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
