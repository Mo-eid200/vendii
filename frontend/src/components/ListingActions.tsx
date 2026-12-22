"use client";

import { Bot, Briefcase, CheckCircle2, Heart, MessageCircle, HandCoins } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toMinor } from "@/lib/format";
import { openChat, whenDockLive } from "@/lib/qpip";
import { useDockConfig } from "./live/MessagingDock";
import type { Listing } from "@/lib/types";
import { JobFit } from "./jobs/JobFit";
import { ApplyPanel, useMyApplication } from "./listing/ApplyPanel";

export function ListingActions({ listing }: { listing: Listing }) {
  const t = useTranslations("listing");
  const tn = useTranslations("nav");
  const te = useTranslations("errors");
  const { session } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"idle" | "message" | "offer" | "apply">("idle");
  const job = listing.sector_key === "jobs";
  const applied = useMyApplication(listing.id, job && Boolean(session) && !listing.is_owner);
  const [text, setText] = useState("");
  const [agentMax, setAgentMax] = useState("");
  const [useAgent, setUseAgent] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const dockCfg = useDockConfig();
  const draft = t("sellerDraft", { title: listing.title });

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

  // "Message the seller", as on the big marketplaces: the chat opens in the messages bar with the listing on top and a
  // ready first line the buyer can send or change. Nothing is sent for them. Without the bar, the box on this page.
  async function messageSeller() {
    if (requireLogin()) return;
    if (!job && dockCfg.data?.listing_chats === "hub") {
      setBusy(true);
      setError(null);
      try {
        // The chat belongs in the bar, under Listings, for the buyer and the seller: wait for the bar if it is
        // still loading rather than opening another page.
        await whenDockLive();
        const r = await api<{ provider: "vendii" | "qpip"; conversation_id: string; space?: string }>("/v1/messaging/listing-chat", {
          method: "POST", body: { listing_id: listing.id },
        });
        if (r.provider === "qpip" && openChat({ space: r.space ?? "vendii", conversationId: r.conversation_id, draft })) return;
        if (r.provider === "qpip") return router.push(`/messages?c=${r.conversation_id}`);
      } catch (e) {
        // The messenger was switched back meanwhile: it wants a first message, so the box below asks for it.
        if (!(e instanceof ApiError && e.problem.code === "empty_message")) {
          setError(e instanceof ApiError ? e.problem.title : te("generic"));
          return;
        }
      } finally {
        setBusy(false);
      }
    }
    if (!text.trim() && !job) setText(draft);
    setMode("message");
  }

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      if (mode === "message") {
        // VENDII opens the chat where its chosen messenger is: its own inbox, or the messages hub.
        const r = await api<{ provider: "vendii" | "qpip"; conversation_id: string; space?: string }>("/v1/messaging/listing-chat", {
          method: "POST", body: { listing_id: listing.id, body: text, client_message_id: newClientId() },
        });
        if (r.provider === "qpip") {
          setMode("idle");
          setText("");
          if (!openChat({ space: r.space ?? "vendii", conversationId: r.conversation_id })) router.push(`/messages?c=${r.conversation_id}`);
        } else {
          router.push(`/inbox?c=${r.conversation_id}`);
        }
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
          {job && session && <JobFit listingId={listing.id} />}
          {job && listing.contact_options.chat && (applied.data ? (
            <Link href={applied.data.conversation_id ? `/inbox?c=${applied.data.conversation_id}` : "/inbox"} className="btn-outline w-full">
              <CheckCircle2 size={18} className="text-trust" /> {t("appliedAlready")}
            </Link>
          ) : (
            <button className="btn-primary w-full" onClick={() => { if (!requireLogin()) setMode("apply"); }}>
              <Briefcase size={18} /> {t("apply")}
            </button>
          ))}
          {listing.contact_options.chat && (
            <button className={job ? "btn-outline w-full" : "btn-primary w-full"} disabled={busy} aria-busy={busy}
                    onClick={() => void messageSeller()}>
              <MessageCircle size={18} /> {busy ? t("openingChat") : job ? t("askQuestion") : t("message")}
            </button>
          )}
          {!job && listing.price.negotiable && listing.price.amount != null && (
            <button className="btn-outline w-full" onClick={() => !requireLogin() && setMode("offer")}>
              <HandCoins size={18} /> {t("makeOffer")}
            </button>
          )}
          {error && <p className="text-sm text-danger" role="alert">{error}</p>}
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
      ) : mode === "apply" ? (
        <ApplyPanel listing={listing} onClose={() => { setMode("idle"); void applied.refetch(); }} />
      ) : (
        <form className="appear space-y-2" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          {mode === "message" ? (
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
            <button type="submit" disabled={busy} className="btn-primary flex-1">{mode === "message" ? t("message") : t("makeOffer")}</button>
            <button type="button" className="btn-ghost" onClick={() => setMode("idle")}>×</button>
          </div>
        </form>
      )}
    </div>
  );
}
