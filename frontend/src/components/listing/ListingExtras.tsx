"use client";

import { Check, Flag, Link2, Phone, Share2 } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** Counts one view per visitor per day (the API de-duplicates); skipped for the owner and for bots. */
export function ViewBeacon({ listingId, isOwner }: { listingId: string; isOwner: boolean }) {
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current || isOwner || navigator.webdriver) return;
    sent.current = true;
    const t = setTimeout(() => void api(`/v1/listings/${listingId}/view`, { method: "POST", body: {} }).catch(() => undefined), 1500);
    return () => clearTimeout(t);
  }, [listingId, isOwner]);
  return null;
}

export function ShareButton({ title, url }: { title: string; url: string }) {
  const t = useTranslations("listing");
  const [copied, setCopied] = useState(false);
  async function share() {
    if (navigator.share) {
      await navigator.share({ title, url }).catch(() => undefined);
      return;
    }
    await navigator.clipboard.writeText(url);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  }
  return (
    <div className="flex gap-2">
      <button type="button" onClick={() => void share()} className="btn-outline h-10 flex-1 px-3 text-sm">
        {copied ? <Check size={16} /> : <Share2 size={16} />} {copied ? t("copied") : t("share")}
      </button>
      <a className="btn-outline h-10 px-3 text-sm" target="_blank" rel="noopener noreferrer"
         href={`https://wa.me/?text=${encodeURIComponent(`${title} ${url}`)}`} aria-label={t("shareWhatsapp")}>
        <WhatsAppIcon /> <span className="sr-only sm:not-sr-only">WhatsApp</span>
      </a>
      <button type="button" className="btn-outline h-10 px-3" aria-label={t("copyLink")}
              onClick={() => void navigator.clipboard.writeText(url).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); })}>
        <Link2 size={16} />
      </button>
    </div>
  );
}

/**
 * Phone and WhatsApp: everyone sees a masked number ("+35569 ••• ••67"); the full one is revealed on request to a
 * signed-in visitor (Google, Apple, Microsoft, email or phone), rate limited, and never sits in the page source.
 */
export function RevealContact({ handle, phone, whatsapp, next, hint }: {
  handle: string; phone: boolean; whatsapp: boolean; next: string; hint?: string | null;
}) {
  const t = useTranslations("listing");
  const { session } = useAuth();
  const router = useRouter();
  const [shown, setShown] = useState<{ value: string; link: string; channel: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!phone && !whatsapp) return null;
  async function reveal(channel: "phone" | "whatsapp") {
    if (!session) return router.push({ pathname: "/login", query: { next } });
    try {
      const r = await api<{ value: string; link: string; channel: string }>(`/v1/profiles/${encodeURIComponent(handle)}/reveal`,
        { method: "POST", query: { channel } });
      setShown(r);
      if (channel === "whatsapp") window.open(r.link, "_blank", "noopener");
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : t("revealFailed"));
    }
  }
  return (
    <div className="space-y-2">
      <div className="flex gap-2">
        {phone && (
          shown?.channel === "phone" ? (
            <a href={shown.link} className="btn-outline flex-1 tabular" dir="ltr"><Phone size={16} /> {shown.value}</a>
          ) : (
            <button type="button" onClick={() => void reveal("phone")} className="btn-outline flex-1 justify-between gap-3">
              <span className="inline-flex items-center gap-2"><Phone size={16} />
                {hint ? <span className="tabular tracking-wide" dir="ltr">{hint}</span> : t("showPhone")}</span>
              {hint && <span className="text-sm font-semibold text-cobalt">{t("show")}</span>}
            </button>
          )
        )}
        {whatsapp && (
          <button type="button" onClick={() => void reveal("whatsapp")} className="btn-outline flex-1"><WhatsAppIcon /> WhatsApp</button>
        )}
      </div>
      {!session && !shown && <p className="text-xs text-ink-soft">{t("signInToSee")}</p>}
      {error && <p className="text-sm text-danger" role="alert">{error}</p>}
    </div>
  );
}

const REASONS = ["scam", "fake_photos", "wrong_info", "wrong_price", "duplicate", "already_sold", "offensive", "other"] as const;

export function ReportButton({ listingId }: { listingId: string }) {
  const t = useTranslations("report");
  const { session } = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState<(typeof REASONS)[number]>("scam");
  const [details, setDetails] = useState("");
  const [state, setState] = useState<"idle" | "busy" | "done" | "error">("idle");
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    if (open) ref.current?.showModal();
    else ref.current?.close();
  }, [open]);
  async function send() {
    setState("busy");
    try {
      await api("/v1/reports", { method: "POST", body: { subject_type: "listing", subject_id: listingId, reason, details: details || null } });
      setState("done");
    } catch {
      setState("error");
    }
  }
  return (
    <>
      <button type="button" onClick={() => (session ? setOpen(true) : router.push("/login"))}
              className="inline-flex items-center gap-1.5 text-sm text-ink-soft underline-offset-4 hover:text-danger hover:underline">
        <Flag size={14} /> {t("cta")}
      </button>
      <dialog ref={ref} onClose={() => setOpen(false)} className="m-auto w-[min(92vw,440px)] rounded-[var(--radius-card)] p-0 backdrop:bg-night/50">
        <div className="space-y-4 p-6">
          <h2 className="text-xl font-bold">{t("title")}</h2>
          {state === "done" ? (
            <>
              <p className="text-ink-soft">{t("thanks")}</p>
              <button className="btn-primary w-full" onClick={() => setOpen(false)}>{t("close")}</button>
            </>
          ) : (
            <>
              <fieldset className="space-y-2">
                <legend className="sr-only">{t("reason")}</legend>
                {REASONS.map((r) => (
                  <label key={r} className={`flex cursor-pointer items-center gap-3 rounded-[var(--radius-control)] border p-3 ${reason === r ? "border-cobalt bg-cobalt-tint" : "border-line"}`}>
                    <input type="radio" name="reason" value={r} checked={reason === r} onChange={() => setReason(r)} className="accent-[var(--color-cobalt)]" />
                    {t(`reasons.${r}`)}
                  </label>
                ))}
              </fieldset>
              <textarea className="field" rows={3} maxLength={1000} placeholder={t("details")} value={details} onChange={(e) => setDetails(e.target.value)} />
              {state === "error" && <p className="text-sm text-danger">{t("failed")}</p>}
              <div className="flex gap-2">
                <button className="btn-danger flex-1" disabled={state === "busy"} onClick={() => void send()}>{t("send")}</button>
                <button className="btn-ghost" onClick={() => setOpen(false)}>{t("cancel")}</button>
              </div>
            </>
          )}
        </div>
      </dialog>
    </>
  );
}

export function WhatsAppIcon({ size = 16 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden fill="currentColor">
      <path d="M12 2a10 10 0 0 0-8.6 15.1L2 22l5-1.3A10 10 0 1 0 12 2Zm0 18.2a8.2 8.2 0 0 1-4.2-1.2l-.3-.2-3 .8.8-2.9-.2-.3A8.2 8.2 0 1 1 12 20.2Zm4.5-6.1c-.2-.1-1.5-.7-1.7-.8-.2-.1-.4-.1-.6.1l-.8 1c-.1.2-.3.2-.5.1a6.7 6.7 0 0 1-3.3-2.9c-.3-.4.3-.4.7-1.3.1-.2 0-.3 0-.4l-.8-1.8c-.2-.5-.4-.4-.6-.4h-.5a1 1 0 0 0-.7.3 3 3 0 0 0-.9 2.2 5.2 5.2 0 0 0 1.1 2.7 11.8 11.8 0 0 0 4.5 4c1.7.7 2.3.8 3.2.6.5-.1 1.5-.6 1.7-1.2.2-.6.2-1.1.2-1.2-.1-.1-.3-.2-.5-.3Z" />
    </svg>
  );
}
