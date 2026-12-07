"use client";

import { Bot, Briefcase, FileText, Heart, MessageCircle, HandCoins, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toMinor } from "@/lib/format";
import type { Listing } from "@/lib/types";
import { uploadMedia } from "@/lib/media";

export function ListingActions({ listing }: { listing: Listing }) {
  const t = useTranslations("listing");
  const tn = useTranslations("nav");
  const te = useTranslations("errors");
  const { session } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"idle" | "message" | "offer" | "apply">("idle");
  const [cv, setCv] = useState<File | null>(null);
  const job = listing.sector_key === "jobs";
  const [text, setText] = useState("");
  const [agentMax, setAgentMax] = useState("");
  const [useAgent, setUseAgent] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (listing.is_owner) {
    return <Link href="/me/listings" className="btn-outline w-full">{tn("myListings")}</Link>;
  }
  const requireLogin = () => {
    if (!session) {
      router.push({ pathname: "/login", query: { next: `/l/${listing.public_code}` } });
      return true;
    }
    return false;
  };

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      if (mode === "message" || mode === "apply") {
        const r = await api<{ conversation_id: string }>("/v1/conversations", {
          method: "POST", body: { listing_id: listing.id, body: text, client_message_id: newClientId() },
        });
        if (mode === "apply" && cv) {
          // The CV travels as a document in the same conversation, so the employer has everything in one place.
          const up = await uploadMedia(cv, "document", cv.type || "application/pdf", api);
          await api(`/v1/conversations/${r.conversation_id}/messages`, {
            method: "POST",
            body: { kind: "document", attachment_ids: [up.asset_id], payload: { file_name: cv.name }, client_message_id: newClientId() },
          });
        }
        router.push(`/inbox?c=${r.conversation_id}`);
      } else {
        const amount = toMinor(text, listing.price.currency ?? "EUR");
        if (!amount) return setError(te("bad_format"));
        const r = await api<{ negotiation_id: string }>("/v1/negotiations", {
          method: "POST", idempotencyKey: newClientId(), body: { listing_id: listing.id, amount },
        });
        const max = agentMax ? toMinor(agentMax, listing.price.currency ?? "EUR") : null;
        let quota = "";
        if (max && max >= amount) {
          // The offer stands either way; if the plan's agent negotiations are used up, the room says so.
          await api(`/v1/negotiations/${r.negotiation_id}/mandate`, {
            method: "PUT", body: { reservation_amount: max, opening_amount: amount, strategy: "balanced" },
          }).catch((e) => { if (e instanceof ApiError && e.status === 402) quota = "?quota=agent_negotiations"; });
        }
        router.push(`/account/deals/${r.negotiation_id}${quota}`);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.problem.title : te("generic"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-2">
      {mode === "idle" ? (
        <>
          {job && listing.contact_options.chat && (
            <button className="btn-primary w-full" onClick={() => { if (!requireLogin()) { setMode("apply"); setText(t("applyGreeting")); } }}>
              <Briefcase size={18} /> {t("apply")}
            </button>
          )}
          {listing.contact_options.chat && (
            <button className={job ? "btn-outline w-full" : "btn-primary w-full"} onClick={() => !requireLogin() && setMode("message")}>
              <MessageCircle size={18} /> {job ? t("askQuestion") : t("message")}
            </button>
          )}
          {!job && listing.price.negotiable && listing.price.amount != null && (
            <button className="btn-outline w-full" onClick={() => !requireLogin() && setMode("offer")}>
              <HandCoins size={18} /> {t("makeOffer")}
            </button>
          )}
          <button
            className="btn-ghost w-full"
            aria-pressed={saved}
            onClick={async () => {
              if (requireLogin()) return;
              const next = !saved;
              setSaved(next); // answer at once; undo if the server says no
              const ok = await api(`/v1/listings/${listing.id}/save`, { method: next ? "PUT" : "DELETE" }).then(() => true, () => false);
              if (!ok) setSaved(!next);
            }}
          >
            <Heart key={String(saved)} size={18} fill={saved ? "currentColor" : "none"} className={saved ? "heart-pop text-danger" : ""} />
            {saved ? t("saved") : t("save")}
          </button>
        </>
      ) : (
        <form className="appear space-y-2" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          {mode === "apply" ? (
            <>
              <textarea className="field h-32 py-3" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} required autoFocus
                        aria-label={t("applyMessage")} dir="auto" />
              {cv ? (
                <div className="flex items-center gap-2 rounded-[var(--radius-control)] bg-canvas p-2.5 text-sm">
                  <FileText size={17} className="shrink-0 text-cobalt" /> <span className="min-w-0 flex-1 truncate">{cv.name}</span>
                  <button type="button" className="btn-ghost h-8 w-8 p-0" onClick={() => setCv(null)} aria-label={t("removeCv")}><X size={15} /></button>
                </div>
              ) : (
                <label className="flex cursor-pointer items-center gap-2 rounded-[var(--radius-control)] border border-dashed border-line-strong p-3 text-sm text-ink-soft hover:border-cobalt hover:text-cobalt">
                  <FileText size={17} /> {t("attachCv")}
                  <input type="file" hidden accept=".pdf,.doc,.docx,application/pdf"
                         onChange={(e) => { const f = e.target.files?.[0]; if (f && f.size <= 25 * 1024 * 1024) setCv(f); e.target.value = ""; }} />
                </label>
              )}
            </>
          ) : mode === "message" ? (
            <textarea className="field h-28 py-3" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} required autoFocus />
          ) : (
            <>
              <input className="field" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)}
                     placeholder={listing.price.currency ?? "EUR"} required autoFocus aria-label={t("makeOffer")} />
              <label className="flex items-start gap-2 rounded-[var(--radius-control)] bg-canvas p-3 text-sm">
                <input type="checkbox" className="mt-0.5 accent-[var(--cobalt)]" checked={useAgent} onChange={(e) => setUseAgent(e.target.checked)} />
                <span><b className="inline-flex items-center gap-1"><Bot size={14} className="text-cobalt" /> {t("agentOffer")}</b>
                  <span className="block text-ink-soft">{t("agentOfferHint")}</span></span>
              </label>
              {useAgent && (
                <input className="field appear" inputMode="decimal" value={agentMax} onChange={(e) => setAgentMax(e.target.value)}
                       placeholder={t("agentMax")} aria-label={t("agentMax")} required />
              )}
            </>
          )}
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
          <div className="flex gap-2">
            <button type="submit" disabled={busy} className="btn-primary flex-1">{mode === "apply" ? t("sendApplication") : mode === "message" ? t("message") : t("makeOffer")}</button>
            <button type="button" className="btn-ghost" onClick={() => setMode("idle")}>×</button>
          </div>
        </form>
      )}
    </div>
  );
}
