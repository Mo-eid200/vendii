"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, FileText, Home, Image as ImageIcon, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Badge, ConfirmDialog, useToast } from "@/components/admin/ui";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { pick, relativeTime } from "@/lib/format";
import type { I18nLabel, VerificationFile, VerificationStatus } from "@/lib/types";

interface Item {
  id: string; listing_id: string; method: "documents" | "visit"; status: VerificationStatus; note: string | null;
  reason: string | null; created_at: string; decided_at: string | null; expires_at: string | null;
  expired_reason: string | null; documents: number; public_code: string; title: string; listing_status: string;
  country_code: string; transaction_type: string; category_name: I18nLabel; location_name: I18nLabel | null;
  requester_name: string; owner_name: string; cover: string | null;
}
interface Detail extends Item {
  files: VerificationFile[];
  history: { id: string; method: string; status: string; reason: string | null; created_at: string }[];
}

const TABS: VerificationStatus[] = ["pending", "verified", "rejected", "expired", "withdrawn"];

/** Owners asking for the "Verified" badge on a property: look at the papers (or visit), then approve or reject. */
export default function Verifications() {
  const t = useTranslations("admin.verify");
  const locale = useLocale();
  const [status, setStatus] = useState<VerificationStatus>("pending");
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const list = useQuery({
    queryKey: ["admin-verifications", status, q],
    queryFn: () => api<Item[]>("/v1/admin/listing-verifications", { query: { status, q: q.trim() || undefined } }),
    refetchInterval: status === "pending" ? 30_000 : false,
  });

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold">{t("title")}</h1>
      <p className="max-w-2xl text-sm text-ink-soft">{t("intro")}</p>
      <div className="flex flex-wrap items-center gap-2">
        {TABS.map((s) => (
          <button key={s} className={`chip h-8 ${status === s ? "chip-on" : ""}`} aria-pressed={status === s}
                  onClick={() => { setStatus(s); setOpen(null); }}>{t(`status.${s}`)}</button>
        ))}
        <input className="field ms-auto h-9 w-56" placeholder={t("search")} value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      {list.isLoading && <div className="skeleton h-32" />}
      {list.data?.length === 0 && <div className="card p-10 text-center text-lg">{t("empty")}</div>}
      {list.data?.map((item) => (
        <article key={item.id} className="card overflow-hidden">
          <button className="grid w-full gap-4 p-4 text-start md:grid-cols-[140px_1fr]" onClick={() => setOpen(open === item.id ? null : item.id)}
                  aria-expanded={open === item.id}>
            {item.cover
              // eslint-disable-next-line @next/next/no-img-element
              ? <img src={item.cover} alt="" className="aspect-[4/3] w-full rounded-md object-cover" />
              : <div className="aspect-[4/3] rounded-md bg-ink/5" />}
            <div className="min-w-0 space-y-1.5">
              <div className="flex flex-wrap items-center gap-2">
                <Badge tone={item.method === "visit" ? "warn" : "neutral"}>
                  {item.method === "visit" ? <Home size={12} /> : <FileText size={12} />} {t(`method.${item.method}`)}
                </Badge>
                {item.documents > 0 && <Badge>{t("files", { n: item.documents })}</Badge>}
                <Badge>{item.country_code}</Badge>
                <Badge>{pick(item.category_name, locale)}</Badge>
                <span className="text-xs text-ink-faint">{relativeTime(item.decided_at ?? item.created_at, locale)}</span>
              </div>
              <p className="text-lg font-bold" dir="auto">{item.title} <span className="text-sm font-normal text-ink-faint">{item.public_code}</span></p>
              <p className="text-sm text-ink-soft">
                {t("owner")}: <span className="font-medium text-ink">{item.owner_name}</span>
                {item.requester_name !== item.owner_name && <> · {t("askedBy")}: <span className="font-medium text-ink">{item.requester_name}</span></>}
                {item.location_name && <> · {pick(item.location_name, locale)}</>}
              </p>
              {item.note && <p className="line-clamp-2 text-sm" dir="auto">“{item.note}”</p>}
              {item.reason && <p className="text-sm text-danger" dir="auto">{item.reason}</p>}
            </div>
          </button>
          {open === item.id && <DetailPanel id={item.id} onDone={() => setOpen(null)} />}
        </article>
      ))}
    </div>
  );
}

function DetailPanel({ id, onDone }: { id: string; onDone(): void }) {
  const t = useTranslations("admin.verify");
  const ta = useTranslations("admin");
  const locale = useLocale();
  const toast = useToast();
  const qc = useQueryClient();
  const d = useQuery({ queryKey: ["admin-verification", id], queryFn: () => api<Detail>(`/v1/admin/listing-verifications/${id}`), staleTime: 0, gcTime: 0 });
  const [rejecting, setRejecting] = useState(false);
  const [approving, setApproving] = useState(false);

  async function decide(action: "approve" | "reject", text?: string) {
    try {
      await api(`/v1/admin/listing-verifications/${id}/${action}`, {
        method: "POST", body: action === "reject" ? { reason: text ?? "" } : { note: text || null },
      });
      toast(action === "approve" ? t("approved") : t("rejected"));
      await qc.invalidateQueries({ queryKey: ["admin-verifications"] });
      onDone();
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : "error", "error");
    }
  }

  if (d.isLoading) return <div className="skeleton m-4 h-24" />;
  if (!d.data) return <p className="p-4 text-danger">{d.error instanceof ApiError ? d.error.problem.title : "error"}</p>;
  const v = d.data;
  return (
    <div className="space-y-4 border-t border-line bg-ink/[0.02] p-4">
      <Link href={`/l/${v.public_code}`} target="_blank" rel="noopener" className="inline-flex items-center gap-1.5 text-sm font-semibold text-brand">
        <ExternalLink size={14} /> {t("openListing")}
      </Link>
      {v.files.length > 0 ? (
        <div>
          <p className="label">{t("papers")}</p>
          <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            {v.files.map((f) => (
              <li key={f.asset_id}>
                <a href={f.url} target="_blank" rel="noreferrer noopener" className="block overflow-hidden rounded-lg border border-line hover:border-ink">
                  {f.kind === "image" && f.thumb
                    // eslint-disable-next-line @next/next/no-img-element
                    ? <img src={f.thumb} alt="" className="aspect-[4/3] w-full object-cover" />
                    : <span className="flex aspect-[4/3] flex-col items-center justify-center gap-1 text-xs text-ink-soft">
                        {f.kind === "image" ? <ImageIcon size={22} /> : <FileText size={22} />}{f.mime_type.split("/")[1]}
                      </span>}
                </a>
              </li>
            ))}
          </ul>
          <p className="mt-1.5 text-xs text-ink-faint">{t("linksExpire")}</p>
        </div>
      ) : v.method === "visit" && <p className="text-sm">{t("visitHelp")}</p>}
      {v.history.length > 0 && (
        <div>
          <p className="label">{t("history")}</p>
          <ul className="space-y-1 text-sm text-ink-soft">
            {v.history.map((h) => (
              <li key={h.id}>{relativeTime(h.created_at, locale)} · {t(`status.${h.status}`)}{h.reason ? ` · ${h.reason}` : ""}</li>
            ))}
          </ul>
        </div>
      )}
      {v.status === "pending" && (
        <div className="flex justify-end gap-2">
          <button className="btn-ghost text-danger" onClick={() => setRejecting(true)}><X size={16} /> {ta("reject")}</button>
          <button className="btn-primary" onClick={() => setApproving(true)}><Check size={16} /> {ta("approve")}</button>
        </div>
      )}
      <ConfirmDialog open={rejecting} title={t("rejectTitle")} body={t("rejectBody")} confirmLabel={ta("reject")} cancelLabel={ta("cancel")}
                     danger askReason reasonLabel={ta("reason")}
                     onConfirm={(r) => { setRejecting(false); void decide("reject", r); }}
                     onClose={() => setRejecting(false)} />
      <ConfirmDialog open={approving} title={t("approveTitle")} body={t("approveBody")} confirmLabel={ta("approve")} cancelLabel={ta("cancel")}
                     onConfirm={() => { setApproving(false); void decide("approve"); }}
                     onClose={() => setApproving(false)} />
    </div>
  );
}
