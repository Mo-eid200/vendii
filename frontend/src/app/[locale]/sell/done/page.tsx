"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight, CheckCircle2, Copy, Eye, Hourglass, Plus, Rocket, Sparkles } from "lucide-react";
import { GoBadge } from "@/components/GoBadge";
import { useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useState } from "react";
import { Link } from "@/i18n/routing";
import { api } from "@/lib/api";
import { displayCode } from "@/lib/format";
import { mediaUrl } from "@/lib/media";
import type { Listing } from "@/lib/types";

export default function SellDonePage() {
  return <Suspense fallback={<div className="container-page py-16"><div className="skeleton mx-auto h-80 max-w-2xl" /></div>}><Done /></Suspense>;
}

/**
 * Where publishing lands: live (with its code, and the promotion if one was bought), or held for a quick
 * look when it resembles another account's listing.
 */
function Done() {
  const t = useTranslations("sellDone");
  const sp = useSearchParams();
  const id = sp.get("id") ?? "";
  const listing = useQuery({ queryKey: ["listing", id], queryFn: () => api<Listing>(`/v1/listings/${id}`), enabled: Boolean(id) });
  const l = listing.data;
  const status = l?.status ?? sp.get("status") ?? "active";
  const code = l?.public_code ?? sp.get("code") ?? "";
  const paid = sp.get("paid");
  const order = sp.get("order");
  const promoLater = sp.get("promo") === "later";
  const review = status === "pending_review";
  const [copied, setCopied] = useState(false);
  const cover = (l?.media.find((m) => m.is_cover) ?? l?.media[0])?.urls;
  const img = cover ? mediaUrl(cover.card_640 ?? cover.thumb_320 ?? Object.values(cover)[0]) : null;

  async function copy() {
    try { await navigator.clipboard.writeText(displayCode(code)); setCopied(true); setTimeout(() => setCopied(false), 1600); } catch { /* no clipboard */ }
  }

  return (
    <div className="container-page max-w-2xl py-10 sm:py-16">
      <div className="card overflow-hidden">
        <div className={`relative px-6 pb-8 pt-10 text-center sm:px-10 ${review ? "bg-signal-tint" : "bg-trust-tint"}`}>
          <span className={`mx-auto flex h-16 w-16 items-center justify-center rounded-full ${review ? "bg-signal text-[#182033]" : "bg-trust text-white"} animate-rise`}>
            {review ? <Hourglass size={30} /> : <CheckCircle2 size={34} />}
          </span>
          <h1 className="mt-5 text-[28px] font-bold sm:text-[34px]">{review ? t("reviewTitle") : t("liveTitle")}</h1>
          <p className="mx-auto mt-2 max-w-md text-ink-soft">{review ? t("reviewBody") : t("liveBody")}</p>
        </div>

        <div className="space-y-6 p-6 sm:p-10">
          {(l || code) && (
            <div className="flex items-center gap-4 rounded-[var(--radius-card)] border border-line p-3">
              {img ? (
                // eslint-disable-next-line @next/next/no-img-element -- CDN webp variant
                <img src={img} alt="" className="h-20 w-24 shrink-0 rounded-xl object-cover" />
              ) : <span className="h-20 w-24 shrink-0 rounded-xl bg-line" />}
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold" dir="auto">{l?.title ?? ""}</p>
                {code && (
                  <button type="button" onClick={() => void copy()} className="mt-1 inline-flex items-center gap-1.5 text-sm text-ink-soft hover:text-cobalt">
                    {t("code")} <b className="tabular text-ink">{displayCode(code)}</b> <Copy size={14} aria-hidden />
                    <span role="status" className="text-trust">{copied ? t("copied") : ""}</span>
                  </button>
                )}
              </div>
            </div>
          )}

          {/* A daily rental takes bookings once its terms are set: rooms and prices for a place, rental terms for a car. */}
          {l?.transaction_type === "rent_short" && (l.sector_key === "real_estate" || l.sector_key === "vehicles") && (
            <div className={`${l.sector_key === "real_estate" ? "go-stay" : "go-car"} flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] bg-book-tint p-4 ring-1 ring-book/25`}>
              <GoBadge size="lg" />
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{t(l.sector_key === "real_estate" ? "goPlaceTitle" : "goCarTitle")}</p>
                <p className="text-sm text-ink-soft">{t(l.sector_key === "real_estate" ? "goPlaceBody" : "goCarBody")}</p>
              </div>
              <Link href={`/account/listings/${id}/${l.sector_key === "real_estate" ? "stay" : "car-rental"}`} className="btn-book h-10 px-4">
                {t("goSetUp")} <ArrowRight size={16} className="rtl:rotate-180" />
              </Link>
            </div>
          )}

          {paid === "1" && (
            <p className="flex items-start gap-3 rounded-[var(--radius-card)] bg-cobalt-tint p-4 text-sm">
              <Sparkles size={18} className="mt-0.5 shrink-0 text-cobalt" />
              <span>{t("promoRunning", { order: order ?? "" })}{sp.get("test") === "1" && <span className="block text-ink-soft">{t("testPaid")}</span>}</span>
            </p>
          )}
          {paid === "0" && (
            <div className="flex flex-wrap items-center gap-3 rounded-[var(--radius-card)] bg-signal-tint p-4 text-sm">
              <span className="min-w-0 flex-1">{t("promoUnpaid")}</span>
              <Link href={`/account/listings/${id}/promote`} className="btn-primary h-10">{t("finishPayment")}</Link>
            </div>
          )}
          {promoLater && <p className="rounded-[var(--radius-card)] bg-canvas p-4 text-sm text-ink-soft">{t("promoLater")}</p>}

          <div className="grid gap-2 sm:grid-cols-2">
            {!review && code && <Link href={`/l/${code}`} className="btn-primary"><Eye size={18} /> {t("view")}</Link>}
            {!review && paid !== "1" && paid !== "0" && (
              <Link href={`/account/listings/${id}/promote`} className="btn-outline"><Rocket size={18} /> {t("upfront")}</Link>
            )}
            <Link href="/sell" className="btn-outline"><Plus size={18} /> {t("another")}</Link>
            <Link href="/account/listings" className="btn-ghost">{t("myListings")}</Link>
          </div>
        </div>
      </div>
    </div>
  );
}
