"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FileText, Home, Loader2, Paperclip, ShieldCheck, Trash2, Upload } from "lucide-react";
import { useParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { useRef, useState } from "react";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { uploadMedia } from "@/lib/media";
import type { Listing, ListingVerificationState, VerificationMethod } from "@/lib/types";

const MAX_FILES = 5;
const DOC_TYPES: Record<string, "image" | "document"> = {
  "image/jpeg": "image", "image/png": "image", "image/webp": "image", "image/heic": "image", "image/heif": "image",
  "application/pdf": "document",
};

interface Picked { asset_id: string; name: string }

/**
 * Ask for the "Verified" badge on a property listing: send the ownership papers (private, only staff see them) or ask
 * for a visit. Shows where the check stands, why it was turned down, and when the badge ends.
 */
export default function VerifyListing() {
  const { id } = useParams<{ id: string }>();
  const tr = useTranslations("verifyListing");
  const listing = useQuery({ queryKey: ["listing-edit", id], queryFn: () => api<Listing>(`/v1/listings/${id}`) });
  const state = useQuery({
    queryKey: ["listing-verification", id],
    queryFn: () => api<ListingVerificationState>(`/v1/listings/${id}/verification`),
    retry: false,
  });

  if (listing.isLoading || state.isLoading) return <div className="space-y-3"><div className="skeleton h-16" /><div className="skeleton h-64" /></div>;
  const l = listing.data;
  const s = state.data;
  if (!l || !s || !s.eligible) return <p className="panel p-6 text-ink-soft">{tr("notFound")}</p>;
  const vehicle = l.sector_key === "vehicles";
  const t = carWords(tr, vehicle);

  return (
    <div className="space-y-6">
      <Link href="/account/listings" className="inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-ink">
        <ArrowLeft size={15} className="rtl:rotate-180" /> {t("back")}
      </Link>
      <div className="flex items-start gap-3">
        <span className="flex h-12 w-12 shrink-0 items-center justify-center rounded-2xl bg-trust text-white"><ShieldCheck size={22} /></span>
        <div className="min-w-0">
          <h1 className="text-[28px] font-bold leading-tight">{t("title")}</h1>
          <p className="truncate text-ink-soft" dir="auto">{l.title}</p>
        </div>
      </div>
      <Status listingId={id} state={s} />
      {canAsk(s) && <RequestForm listingId={id} attemptsLeft={s.attempts_left} vehicle={vehicle} />}
      <section className="panel space-y-2 p-5 text-sm text-ink-soft">
        <h2 className="font-semibold text-ink">{t("howTitle")}</h2>
        <p>{t("how1")}</p>
        <p>{t("how2")}</p>
        <p>{t("how3")}</p>
      </section>
    </div>
  );
}

function canAsk(s: ListingVerificationState): boolean {
  const st = s.current?.status;
  return st !== "pending" && !s.verified && (s.attempts_left ?? 1) > 0;
}

function Status({ listingId, state }: { listingId: string; state: ListingVerificationState }) {
  const t = useTranslations("verifyListing");
  const locale = useLocale();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const cur = state.current;
  const date = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString(locale, { dateStyle: "long" }) : "");

  async function withdraw() {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/verification`, { method: "DELETE" });
      await qc.invalidateQueries({ queryKey: ["listing-verification", listingId] });
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("error"));
    } finally {
      setBusy(false);
    }
  }

  if (!cur) return null;
  const tone = state.verified ? "border-trust bg-trust-tint" : cur.status === "rejected" ? "border-danger bg-danger-tint" : "border-line";
  return (
    <section className={`panel space-y-2 border p-5 ${tone}`} aria-live="polite">
      <p className="font-semibold">
        {state.verified ? t("statusVerified", { date: date(cur.expires_at) })
          : cur.status === "pending" ? t(cur.method === "visit" ? "statusPendingVisit" : "statusPending")
          : cur.status === "rejected" ? t("statusRejected")
          : cur.status === "expired" ? t(cur.expired_reason === "listing_changed" ? "statusChanged" : "statusExpired")
          : t("statusWithdrawn")}
      </p>
      {cur.status === "rejected" && cur.reason && <p className="text-sm" dir="auto">{t("reason", { reason: cur.reason })}</p>}
      {cur.status === "pending" && (
        <p className="text-sm text-ink-soft">
          {t("sentOn", { date: date(cur.created_at) })}
          {cur.documents > 0 && ` · ${t("files", { n: cur.documents })}`}
        </p>
      )}
      {state.files.length > 0 && cur.status === "pending" && (
        <ul className="flex flex-wrap gap-2 pt-1">
          {state.files.map((f) => (
            <li key={f.asset_id}>
              <a href={f.url} target="_blank" rel="noreferrer noopener"
                 className="chip h-8"><Paperclip size={13} /> {f.kind === "image" ? t("photo") : t("document")}</a>
            </li>
          ))}
        </ul>
      )}
      {state.attempts_left === 0 && !state.verified && cur.status !== "pending" && (
        <p className="text-sm text-ink-soft">{t("waitBeforeAsking")}</p>
      )}
      {cur.status === "pending" && (
        <button className="btn-ghost h-9 px-3 text-sm text-danger" disabled={busy} onClick={() => void withdraw()}>
          {busy ? <Loader2 size={15} className="animate-spin" /> : <Trash2 size={15} />} {t("withdraw")}
        </button>
      )}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </section>
  );
}

function RequestForm({ listingId, attemptsLeft, vehicle }: { listingId: string; attemptsLeft: number | null; vehicle: boolean }) {
  const t = carWords(useTranslations("verifyListing"), vehicle);
  const qc = useQueryClient();
  const [method, setMethod] = useState<VerificationMethod>("documents");
  const [files, setFiles] = useState<Picked[]>([]);
  const [note, setNote] = useState("");
  const [uploading, setUploading] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  async function add(list: FileList | null) {
    if (!list?.length) return;
    const room = MAX_FILES - files.length;
    const picked = [...list].slice(0, room);
    setError(list.length > room ? t("tooMany", { n: MAX_FILES }) : null);
    setUploading((n) => n + picked.length);
    await Promise.all(picked.map(async (f) => {
      try {
        const kind = DOC_TYPES[f.type];
        if (!kind) throw new Error("type");
        const up = await uploadMedia(f, kind, f.type, api, "verification");
        setFiles((cur) => (cur.length >= MAX_FILES ? cur : [...cur, { asset_id: up.asset_id, name: f.name }]));
      } catch (e) {
        setError(e instanceof Error && e.message === "type" ? t("badType") : t("uploadFailed"));
      } finally {
        setUploading((n) => n - 1);
      }
    }));
    if (input.current) input.current.value = "";
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await api(`/v1/listings/${listingId}/verification`, {
        method: "POST",
        body: { method, document_asset_ids: method === "documents" ? files.map((f) => f.asset_id) : [], note: note.trim() || null },
      });
      setFiles([]);
      setNote("");
      await qc.invalidateQueries({ queryKey: ["listing-verification", listingId] });
    } catch (e) {
      const code = e instanceof ApiError ? e.problem.code : "";
      setError(t.has(`err.${code}`) ? t(`err.${code}`) : e instanceof ApiError ? e.problem.title : t("error"));
    } finally {
      setBusy(false);
    }
  }

  const ready = method === "visit" || files.length > 0;
  return (
    <section className="panel space-y-4 p-5">
      <h2 className="text-lg font-bold">{t("askTitle")}</h2>
      <div className="grid gap-2 sm:grid-cols-2" role="radiogroup" aria-label={t("askTitle")}>
        {(["documents", "visit"] as const).map((m) => (
          <button key={m} type="button" role="radio" aria-checked={method === m} onClick={() => setMethod(m)}
                  className={`flex items-start gap-3 rounded-2xl border p-4 text-start transition ${method === m ? "border-ink ring-1 ring-ink" : "border-line hover:border-ink-faint"}`}>
            {m === "documents" ? <FileText size={20} className="mt-0.5 shrink-0" /> : <Home size={20} className="mt-0.5 shrink-0" />}
            <span><span className="block font-semibold">{t(`method.${m}`)}</span>
              <span className="block text-sm text-ink-soft">{t(`methodHint.${m}`)}</span></span>
          </button>
        ))}
      </div>

      {method === "documents" && (
        <div className="space-y-2">
          <p className="text-sm text-ink-soft">{t("docsHelp")}</p>
          <ul className="space-y-1.5">
            {files.map((f) => (
              <li key={f.asset_id} className="flex items-center justify-between gap-2 rounded-xl border border-line px-3 py-2 text-sm">
                <span className="flex min-w-0 items-center gap-2"><Paperclip size={14} className="shrink-0" /><span className="truncate" dir="auto">{f.name}</span></span>
                <button type="button" className="text-ink-soft hover:text-danger" aria-label={t("remove")}
                        onClick={() => setFiles((cur) => cur.filter((x) => x.asset_id !== f.asset_id))}><Trash2 size={15} /></button>
              </li>
            ))}
          </ul>
          {files.length < MAX_FILES && (
            <label className="btn-ghost inline-flex h-10 cursor-pointer items-center gap-2 border border-dashed border-line px-4">
              {uploading > 0 ? <Loader2 size={16} className="animate-spin" /> : <Upload size={16} />} {t("addFiles")}
              <input ref={input} type="file" className="sr-only" multiple accept={Object.keys(DOC_TYPES).join(",")}
                     onChange={(e) => void add(e.target.files)} />
            </label>
          )}
          <p className="text-xs text-ink-faint">{t("private")}</p>
        </div>
      )}

      <label className="block">
        <span className="label">{method === "visit" ? t("noteVisit") : t("note")}</span>
        <textarea className="field min-h-24" maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} dir="auto"
                  placeholder={method === "visit" ? t("noteVisitPlaceholder") : ""} />
      </label>

      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
      <div className="flex flex-wrap items-center gap-3">
        <button className="btn-primary" disabled={!ready || busy || uploading > 0} onClick={() => void submit()}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <ShieldCheck size={16} />} {t("send")}
        </button>
        {attemptsLeft != null && attemptsLeft < 3 && <span className="text-sm text-ink-soft">{t("attemptsLeft", { n: attemptsLeft })}</span>}
      </div>
    </section>
  );
}

/** A vehicle is checked from its registration and ownership papers, or seen in person: its own words for these keys. */
const CAR_KEYS = new Set(["title", "how1", "methodHint.documents", "methodHint.visit", "noteVisitPlaceholder"]);

type Tr = ReturnType<typeof useTranslations>;

function carWords(tr: Tr, vehicle: boolean) {
  const t = (key: string, values?: Record<string, string | number>) => tr(vehicle && CAR_KEYS.has(key) ? `car.${key}` : key, values);
  t.has = (key: string) => tr.has(key);
  return t;
}
