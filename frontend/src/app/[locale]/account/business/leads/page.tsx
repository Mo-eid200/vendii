"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, Download, Loader2, MessageCircle, NotebookPen, Target } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { Collapse } from "@/components/motion/Collapse";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { downloadLeads, isSeller, LEAD_STAGES, leadHref, type Lead, type LeadsBoard, type LeadStage } from "@/lib/agency";
import { useWorkspace } from "@/lib/workspace";

const STAGE_STYLE: Record<LeadStage, string> = {
  new: "bg-cobalt-tint text-cobalt", contacted: "bg-signal-tint text-ink", viewing: "bg-cobalt-tint text-cobalt",
  offer: "bg-signal-tint text-ink", won: "bg-trust-tint text-trust", lost: "bg-canvas text-ink-soft",
};

/** Everyone who wrote about or booked a viewing of the agency's listings, as one pipeline the team works through. */
export default function LeadsPage() {
  const t = useTranslations("agency");
  const ws = useWorkspace();
  const router = useRouter();
  const qc = useQueryClient();
  const seller = isSeller(ws.business?.role);
  const [stage, setStage] = useState<LeadStage | "">("");
  const [assignee, setAssignee] = useState("");
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const key = ["business-leads", ws.business?.account_id, stage, assignee, source];
  const q = useQuery({
    queryKey: key, enabled: ws.mode === "business" && seller,
    queryFn: () => api<LeadsBoard>("/v1/business/leads", { query: { stage: stage || undefined, assignee: assignee || undefined, source: source || undefined } }),
  });

  useEffect(() => {
    if (ws.ready && ws.mode !== "business") router.replace("/account");
  }, [ws.ready, ws.mode, router]);

  async function patch(lead: Lead, body: Record<string, unknown>) {
    const id = `${lead.source}:${lead.source_id}`;
    setBusy(id);
    setError(null);
    try {
      await api(`/v1/business/leads/${lead.source}/${lead.source_id}`, { method: "PATCH", body });
      await qc.invalidateQueries({ queryKey: ["business-leads", ws.business?.account_id] });
      return true;
    } catch (err) {
      const c = err instanceof ApiError ? err.problem.code : "";
      setError(c && t.has(`errors.${c}`) ? t(`errors.${c}`) : err instanceof ApiError ? err.problem.title : t("errors.network"));
      return false;
    } finally {
      setBusy(null);
    }
  }

  async function exportCsv() {
    setExporting(true);
    setError(null);
    try {
      await downloadLeads({ stage, assignee });
    } catch {
      setError(t("errors.network"));
    } finally {
      setExporting(false);
    }
  }

  if (ws.ready && ws.mode === "business" && !seller) {
    return <p className="panel p-8 text-center text-ink-soft">{t("leads.sellersOnly")}</p>;
  }

  const data = q.data;
  const total = data ? Object.values(data.counts).reduce((a, b) => a + b, 0) : 0;
  const open = data ? data.counts.new + data.counts.contacted + data.counts.viewing + data.counts.offer : 0;

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-center gap-3">
        <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-ink/5"><Target size={22} /></span>
        <div className="me-auto">
          <h1 className="text-[28px] font-bold leading-tight">{t("leads.title")}</h1>
          <p className="text-sm text-ink-soft">{data?.can_assign ? t("leads.introManager", { days: data.days }) : t("leads.introAgent", { days: data?.days ?? 180 })}</p>
        </div>
        <button type="button" className="btn-ghost" disabled={exporting || !total} onClick={() => void exportCsv()}>
          {exporting ? <Loader2 size={16} className="animate-spin" /> : <Download size={16} />} {t("leads.export")}
        </button>
      </header>

      {data && (
        <section className="grid grid-cols-3 gap-2 sm:grid-cols-6" aria-label={t("leads.pipeline")}>
          {LEAD_STAGES.map((s) => (
            <button key={s} type="button" aria-pressed={stage === s} onClick={() => setStage(stage === s ? "" : s)}
                    className={`card p-3 text-start transition ${stage === s ? "ring-2 ring-cobalt" : "hover:border-ink/20"}`}>
              <span className="block text-2xl font-bold tabular">{data.counts[s] ?? 0}</span>
              <span className="text-sm text-ink-soft">{t(`leads.stages.${s}`)}</span>
            </button>
          ))}
        </section>
      )}

      <div className="flex flex-wrap items-center gap-2">
        <span className="me-auto text-sm text-ink-soft">{data ? t("leads.summary", { open, total }) : ""}</span>
        <select className="field h-10 w-auto" value={source} aria-label={t("leads.source")} onChange={(e) => setSource(e.target.value)}>
          <option value="">{t("leads.allSources")}</option>
          <option value="conversation">{t("leads.sources.conversation")}</option>
          <option value="viewing">{t("leads.sources.viewing")}</option>
        </select>
        {data?.can_assign && (
          <select className="field h-10 w-auto" value={assignee} aria-label={t("leads.assignee")} onChange={(e) => setAssignee(e.target.value)}>
            <option value="">{t("leads.everyone")}</option>
            <option value="me">{t("leads.mine")}</option>
            <option value="none">{t("leads.unassigned")}</option>
            {data.team.map((p) => <option key={p.user_id} value={p.user_id}>{p.display_name ?? p.handle ?? "—"}</option>)}
          </select>
        )}
      </div>

      {error && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{error}</p>}

      {q.isLoading && <div className="space-y-3"><div className="skeleton h-24" /><div className="skeleton h-24" /></div>}
      {data && data.items.length === 0 && (
        <p className="panel p-8 text-center text-ink-soft">{total ? t("leads.noneHere") : t("leads.empty")}</p>
      )}

      <ul className="space-y-3">
        {data?.items.map((lead) => (
          <LeadRow key={`${lead.source}:${lead.source_id}`} lead={lead} board={data}
                   busy={busy === `${lead.source}:${lead.source_id}`} onPatch={(body) => patch(lead, body)} />
        ))}
      </ul>
    </div>
  );
}

function LeadRow({ lead, board, busy, onPatch }: {
  lead: Lead; board: LeadsBoard; busy: boolean; onPatch(body: Record<string, unknown>): Promise<boolean>;
}) {
  const t = useTranslations("agency");
  const locale = useLocale();
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState(lead.note ?? "");
  useEffect(() => setNote(lead.note ?? ""), [lead.note]);
  const when = (iso: string) => new Date(iso).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" });
  const Icon = lead.source === "conversation" ? MessageCircle : CalendarClock;

  return (
    <li className="card">
      <div className="flex flex-wrap items-center gap-3 p-4 sm:px-5">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-canvas text-ink-soft" title={t(`leads.sources.${lead.source}`)}>
          <Icon size={18} />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate font-semibold" dir="auto">{lead.contact_name}</p>
          <p className="truncate text-sm text-ink-soft">
            <Link href={`/l/${lead.public_code}`} className="hover:text-cobalt" dir="auto">{lead.listing_title}</Link>
            <span className="ms-2 font-mono text-xs">{lead.public_code}</span>
          </p>
          <p className="text-xs text-ink-faint">
            {lead.viewing_at
              ? t("leads.viewingAt", { when: when(lead.viewing_at), status: lead.viewing_status ? t.has(`leads.viewingStatus.${lead.viewing_status}`) ? t(`leads.viewingStatus.${lead.viewing_status}`) : lead.viewing_status : "" })
              : t("leads.lastActivity", { when: when(lead.activity_at) })}
          </p>
        </div>
        <select className={`field h-10 w-auto font-semibold ${STAGE_STYLE[lead.stage]}`} value={lead.stage} disabled={busy}
                aria-label={t("leads.stage")} onChange={(e) => void onPatch({ stage: e.target.value })}>
          {LEAD_STAGES.map((s) => <option key={s} value={s}>{t(`leads.stages.${s}`)}</option>)}
        </select>
        {board.can_assign ? (
          <select className="field h-10 w-auto" value={lead.assignee_user_id ?? ""} disabled={busy} aria-label={t("leads.assignee")}
                  onChange={(e) => void onPatch(e.target.value ? { assignee_user_id: e.target.value } : { unassign: true })}>
            <option value="">{t("leads.unassigned")}</option>
            {board.team.map((p) => <option key={p.user_id} value={p.user_id}>{p.display_name ?? p.handle ?? "—"}</option>)}
          </select>
        ) : (
          lead.assignee_name && <span className="chip h-8 cursor-default">{lead.assignee_name}</span>
        )}
        <button type="button" className={`btn-ghost h-10 w-10 p-0 ${lead.note ? "text-cobalt" : ""}`} aria-expanded={noteOpen}
                aria-label={t("leads.note")} onClick={() => setNoteOpen(!noteOpen)}>
          <NotebookPen size={17} />
        </button>
        <Link href={leadHref(lead)} className="btn-primary h-10 px-4 text-sm">
          {lead.source === "conversation" ? t("leads.openChat") : t("leads.openViewing")}
        </Link>
      </div>
      {lead.note && !noteOpen && <p className="mx-4 mb-3 whitespace-pre-line rounded-lg bg-canvas px-3 py-2 text-sm text-ink-soft sm:mx-5" dir="auto">{lead.note}</p>}
      <Collapse open={noteOpen}>
        <div className="space-y-2 border-t border-line p-4 sm:px-5">
          <textarea className="field min-h-24" maxLength={1000} value={note} dir="auto" placeholder={t("leads.notePlaceholder")}
                    onChange={(e) => setNote(e.target.value)} />
          <div className="flex items-center gap-3">
            <button type="button" className="btn-primary h-10 px-4 text-sm" disabled={busy || note === (lead.note ?? "")}
                    onClick={async () => { if (await onPatch({ note })) setNoteOpen(false); }}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : null} {t("leads.saveNote")}
            </button>
            <span className="text-xs text-ink-faint">{t("leads.noteHint")}</span>
          </div>
        </div>
      </Collapse>
    </li>
  );
}
