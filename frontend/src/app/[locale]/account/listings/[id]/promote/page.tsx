"use client";

import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, CreditCard, Loader2 } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useState } from "react";
import { EMPTY_SELECTION, PromoPicker, PromoSummary, selectionItems, type PromoSelection } from "@/components/promote/PromoPicker";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import type { PromoteCatalog, PromoteQuote } from "@/lib/types";

export default function PromotePage() {
  return <Suspense fallback={<div className="skeleton h-96" />}><Promote /></Suspense>;
}

/**
 * Promote one listing: pick a level (or none), up to two ribbons, an optional flash deal — each with its
 * own duration. The total is always recomputed by the server; the summary shows exactly what will be paid.
 */
function Promote() {
  const t = useTranslations("promote");
  const te = useTranslations("errors");
  const { id } = useParams<{ id: string }>();
  const sp = useSearchParams();
  const paidCode = sp.get("paid");
  const cat = useQuery({ queryKey: ["promote", id], queryFn: () => api<PromoteCatalog>(`/v1/listings/${id}/promote`) });

  // Picked while posting and not paid yet: start from those picks.
  const [sel, setSel] = useState<PromoSelection>(() => {
    try {
      const raw = typeof window !== "undefined" ? sessionStorage.getItem(`vendii.promo.pick.${id}`) : null;
      return raw ? { ...EMPTY_SELECTION, ...(JSON.parse(raw) as Partial<PromoSelection>) } : EMPTY_SELECTION;
    } catch { return EMPTY_SELECTION; }
  });
  // On another device (or after the tab closed) the picks come back from the listing itself, once.
  const [seeded, setSeeded] = useState(false);
  useEffect(() => {
    if (seeded || !cat.data) return;
    setSeeded(true);
    const saved = cat.data.pick;
    if (saved && JSON.stringify(sel) === JSON.stringify(EMPTY_SELECTION)) setSel({ ...EMPTY_SELECTION, ...saved });
  }, [cat.data, seeded, sel]);
  const isNew = sp.get("new") === "1";
  const [, setQuote] = useState<PromoteQuote | null>(null);  // the server double-checks the picks (errors show below)
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ order_id: string; code: string } | null>(null);
  const [done, setDone] = useState<string | null>(paidCode);

  const c = cat.data;
  const listingCurrency = c?.listing.price_currency ?? "EUR";
  const listingPrice = useMemo(() => ({ amount: c?.listing.price_amount ?? null, currency: listingCurrency }), [c, listingCurrency]);
  const items = useMemo(() => selectionItems(sel, c, listingPrice), [sel, c, listingPrice]);

  useEffect(() => {
    if (!items.length) { setQuote(null); setQuoteError(null); return; }
    const h = setTimeout(() => {
      api<PromoteQuote>(`/v1/listings/${id}/promote/quote`, { method: "POST", body: { items } })
        .then((q) => { setQuote(q); setQuoteError(null); })
        .catch((e) => { setQuote(null); setQuoteError(e instanceof ApiError ? errorText(t, e, te) : t("errors.generic")); });
    }, 350);
    return () => clearTimeout(h);
  }, [items, id, t]);

  async function pay() {
    setBusy(true);
    try {
      const r = await api<{ order_id: string; code: string; status: string; redirect_url: string | null }>(
        `/v1/listings/${id}/promote/checkout`, { method: "POST", body: { items } });
      try { sessionStorage.removeItem(`vendii.promo.pick.${id}`); } catch { /* private mode */ }
      if (r.status === "paid") setDone(r.code);
      else if (r.redirect_url) window.location.href = r.redirect_url;
      else setPending({ order_id: r.order_id, code: r.code });
    } catch (e) {
      setQuoteError(e instanceof ApiError ? errorText(t, e, te) : t("errors.generic"));
    } finally {
      setBusy(false);
    }
  }

  async function payTest() {
    if (!pending) return;
    setBusy(true);
    try {
      await api(`/v1/promotions/orders/${pending.order_id}/pay-test`, { method: "POST", body: {} });
      setDone(pending.code);
      setPending(null);
    } finally {
      setBusy(false);
    }
  }

  if (cat.isError) return <p className="panel p-8 text-center text-ink-soft">{t("notAllowed")}</p>;
  if (!c) return <div className="space-y-4"><div className="skeleton h-24" /><div className="skeleton h-80" /></div>;

  if (done) {
    return (
      <div className="card mx-auto max-w-xl space-y-4 p-8 text-center">
        <CheckCircle2 size={48} className="mx-auto text-trust" />
        <h1 className="text-[28px] font-bold">{t("doneTitle")}</h1>
        <p className="text-ink-soft">{t("doneBody", { code: done })}</p>
        <div className="flex justify-center gap-2">
          <Link href={`/l/${c.listing.code}`} className="btn-primary">{t("viewListing")}</Link>
          <Link href="/account/listings" className="btn-outline">{t("backToListings")}</Link>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <header>
        <p className="text-sm text-ink-soft">{t("eyebrow")}</p>
        <h1 className="mt-1 text-[30px] font-bold sm:text-[36px]">{t("title")}</h1>
        <p className="mt-1 text-ink-soft" dir="auto">{c.listing.title}</p>
        {isNew && <p className="mt-3 rounded-lg bg-trust-tint px-3 py-2 text-sm text-trust">{t("newListing")}</p>}
      </header>

      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0">
          <PromoPicker offer={c} value={sel} onChange={setSel} card={c.card ?? null} listingPrice={listingPrice} />
        </div>

        {/* summary */}
        <aside className="card space-y-4 p-6 lg:sticky lg:top-24">
          <h2 className="text-lg font-bold">{t("summary")}</h2>
          <PromoSummary offer={c} selection={sel} listingPrice={listingPrice} />
          {quoteError && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{quoteError}</p>}
          {pending ? (
            <div className="space-y-2 rounded-[var(--radius-control)] bg-signal-tint p-3">
              <p className="text-sm">{t("testMode", { code: pending.code })}</p>
              <button className="btn-dark w-full" disabled={busy} onClick={() => void payTest()}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <CreditCard size={16} />} {t("payTest")}
              </button>
            </div>
          ) : (
            <>
              {c.payments_open === false && (
                <p className="rounded-lg bg-signal-tint px-3 py-2 text-sm" role="status">{te("payments_unavailable")}</p>
              )}
              <button className="btn-primary w-full" disabled={c.payments_open === false || !items.length || Boolean(quoteError) || busy} onClick={() => void pay()}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <CreditCard size={16} />} {t("pay")}
              </button>
            </>
          )}
          <p className="text-xs text-ink-soft">{t("terms")}</p>
          {isNew && <Link href={`/l/${c.listing.code}`} className="btn-ghost w-full">{t("skip")}</Link>}
        </aside>
      </div>
    </div>
  );
}

function errorText(t: ReturnType<typeof useTranslations>, e: ApiError, te?: ReturnType<typeof useTranslations>): string {
  const code = e.problem.code ?? "";
  if (t.has(`errors.${code}`)) return t(`errors.${code}`);
  return code && te?.has(code) ? te(code) : e.problem.title;
}
