"use client";

import { Check, Copy, Link2, Loader2, RefreshCw } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { DIRECT_API_URL } from "@/lib/api";

/**
 * A private calendar address for one stay room type or one rental car: the host pastes it into Booking.com, Airbnb or
 * Google Calendar so the nights or hours taken on VENDII show there. Make, copy, replace or turn off.
 */
export function CalendarFeed({ path, token, onRotate, label }: {
  /** "stays" or "car-rentals": where the feed is served. */
  path: "stays" | "car-rentals"; token: string | null | undefined; label?: string;
  onRotate(off: boolean): Promise<void>;
}) {
  const t = useTranslations("goCalendar");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const base = DIRECT_API_URL || (typeof window === "undefined" ? "" : window.location.origin);
  const url = token ? `${base}/v1/${path}/calendar/${token}.ics` : null;

  async function rotate(off: boolean) {
    setBusy(true);
    try { await onRotate(off); } finally { setBusy(false); }
  }
  function copy() {
    if (!url) return;
    void navigator.clipboard.writeText(url).then(() => { setCopied(true); setTimeout(() => setCopied(false), 2000); });
  }

  return (
    <div className="space-y-2.5">
      {label && <p className="font-semibold" dir="auto">{label}</p>}
      {url ? (
        <>
          <div className="flex gap-2">
            <input className="field h-11 min-w-0 font-mono text-xs" readOnly value={url} dir="ltr"
                   onFocus={(e) => e.target.select()} aria-label={label ? `${t("title")}: ${label}` : t("title")} />
            <button type="button" className="btn h-11 shrink-0 border border-line-strong" onClick={copy}>
              {copied ? <Check size={16} /> : <Copy size={16} />} {t(copied ? "copied" : "copy")}
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            <button type="button" className="chip h-8" disabled={busy} onClick={() => void rotate(false)}><RefreshCw size={14} /> {t("newLink")}</button>
            <button type="button" className="chip h-8 text-danger" disabled={busy} onClick={() => void rotate(true)}>{t("stop")}</button>
          </div>
        </>
      ) : (
        <button type="button" className="btn h-10 border border-line-strong" disabled={busy} onClick={() => void rotate(false)}>
          {busy ? <Loader2 size={16} className="animate-spin" /> : <Link2 size={16} />} {t("make")}
        </button>
      )}
    </div>
  );
}
