"use client";

import { Heart, MessageCircle, HandCoins } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { Link, useRouter } from "@/i18n/routing";
import { api, ApiError, newClientId } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { toMinor } from "@/lib/format";
import type { Listing } from "@/lib/types";

export function ListingActions({ listing }: { listing: Listing }) {
  const t = useTranslations("listing");
  const tn = useTranslations("nav");
  const te = useTranslations("errors");
  const { session } = useAuth();
  const router = useRouter();
  const [mode, setMode] = useState<"idle" | "message" | "offer">("idle");
  const [text, setText] = useState("");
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
      if (mode === "message") {
        const r = await api<{ conversation_id: string }>("/v1/conversations", {
          method: "POST", body: { listing_id: listing.id, body: text, client_message_id: newClientId() },
        });
        router.push(`/inbox?c=${r.conversation_id}`);
      } else {
        const amount = toMinor(text, listing.price.currency ?? "EUR");
        if (!amount) return setError(te("bad_format"));
        const r = await api<{ conversation_id: string }>("/v1/negotiations", {
          method: "POST", idempotencyKey: newClientId(), body: { listing_id: listing.id, amount },
        });
        router.push(`/inbox?c=${r.conversation_id}`);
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
          {listing.contact_options.chat && (
            <button className="btn-primary w-full" onClick={() => !requireLogin() && setMode("message")}>
              <MessageCircle size={18} /> {t("message")}
            </button>
          )}
          {listing.price.negotiable && listing.price.amount != null && (
            <button className="btn-outline w-full" onClick={() => !requireLogin() && setMode("offer")}>
              <HandCoins size={18} /> {t("makeOffer")}
            </button>
          )}
          <button
            className="btn-ghost w-full"
            aria-pressed={saved}
            onClick={async () => {
              if (requireLogin()) return;
              await api(`/v1/listings/${listing.id}/save`, { method: saved ? "DELETE" : "PUT" }).catch(() => undefined);
              setSaved(!saved);
            }}
          >
            <Heart size={18} fill={saved ? "currentColor" : "none"} /> {saved ? t("saved") : t("save")}
          </button>
        </>
      ) : (
        <form className="space-y-2" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
          {mode === "message" ? (
            <textarea className="field h-28 py-3" value={text} onChange={(e) => setText(e.target.value)} maxLength={4000} required autoFocus />
          ) : (
            <input className="field" inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)}
                   placeholder={listing.price.currency ?? "EUR"} required autoFocus />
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
