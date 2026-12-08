"use client";

import { useQuery } from "@tanstack/react-query";
import { Check, CheckCircle2, CreditCard, Eye, Loader2, Megaphone, Minus, Sparkles, Zap } from "lucide-react";
import { useParams, useSearchParams } from "next/navigation";
import { useLocale, useTranslations } from "next-intl";
import { Suspense, useEffect, useMemo, useState, type ReactNode } from "react";
import { ListingCard as Card, type CardLabels } from "@/components/ListingCard";
import { RibbonTag, TierPill, ToneRail } from "@/components/PromoBadges";
import { Link } from "@/i18n/routing";
import { api, ApiError } from "@/lib/api";
import { formatMoney, toMinor } from "@/lib/format";
import type { Promo, PromoteCatalog, PromoteQuote } from "@/lib/types";

type Item = { product_key: string; duration_key: string; flash_price?: number };

export default function PromotePage() {
  return <Suspense fallback={<div className="skeleton h-96" />}><Promote /></Suspense>;
}

/**
 * Promote one listing: pick a level (or none), up to two ribbons, an optional flash deal — each with its
 * own duration. The total is always recomputed by the server; the summary shows exactly what will be paid.
 */
function Promote() {
  const t = useTranslations("promote");
  const locale = useLocale();
  const { id } = useParams<{ id: string }>();
  const sp = useSearchParams();
  const paidCode = sp.get("paid");
  const cat = useQuery({ queryKey: ["promote", id], queryFn: () => api<PromoteCatalog>(`/v1/listings/${id}/promote`) });

  const [tier, setTier] = useState<string | null>(null);
  const [tierDur, setTierDur] = useState("7d");
  const [ribbons, setRibbons] = useState<Record<string, string>>({});  // key → duration
  const [flashOn, setFlashOn] = useState(false);
  const [flashDur, setFlashDur] = useState("3d");
  const [flashPrice, setFlashPrice] = useState("");
  const [social, setSocial] = useState<string | null>(null);
  const [socialDur, setSocialDur] = useState("7d");
  const isNew = sp.get("new") === "1";
  const [quote, setQuote] = useState<PromoteQuote | null>(null);
  const [quoteError, setQuoteError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState<{ order_id: string; code: string } | null>(null);
  const [done, setDone] = useState<string | null>(paidCode);

  const c = cat.data;
  const listingCurrency = c?.listing.price_currency ?? "EUR";
  const money = (v: number, cur = c?.currency ?? "EUR") => formatMoney({ amount: v, currency: cur }, locale) ?? "";
  const tiers = c?.products.filter((p) => p.kind === "tier") ?? [];
  const ribbonProducts = c?.products.filter((p) => p.kind === "ribbon") ?? [];
  const flash = c?.products.find((p) => p.kind === "flash");
  const socials = c?.products.filter((p) => p.kind === "social") ?? [];
  const launchPct = c?.launch?.pct ?? 0;
  /** Base price, struck through with the launch price beside it while the offer runs. */
  const tag = (v: number): ReactNode => launchPct
    ? <><s className="me-1 text-ink-faint">{money(v)}</s><b className="text-trust">{money(Math.round(v * (100 - launchPct) / 100))}</b></>
    : money(v);

  const items: Item[] = useMemo(() => {
    const out: Item[] = [];
    if (tier) out.push({ product_key: tier, duration_key: tierDur });
    for (const [k, d] of Object.entries(ribbons)) out.push({ product_key: k, duration_key: d });
    if (social) out.push({ product_key: social, duration_key: socialDur });
    if (flashOn && flash) {
      const minor = flashPrice ? toMinor(flashPrice, listingCurrency) : null;
      out.push({ product_key: flash.key, duration_key: flashDur, flash_price: minor ?? undefined });
    }
    return out;
  }, [tier, tierDur, ribbons, social, socialDur, flashOn, flash, flashDur, flashPrice, listingCurrency]);

  useEffect(() => {
    if (!items.length) { setQuote(null); setQuoteError(null); return; }
    const h = setTimeout(() => {
      api<PromoteQuote>(`/v1/listings/${id}/promote/quote`, { method: "POST", body: { items } })
        .then((q) => { setQuote(q); setQuoteError(null); })
        .catch((e) => { setQuote(null); setQuoteError(e instanceof ApiError ? errorText(t, e) : t("errors.generic")); });
    }, 350);
    return () => clearTimeout(h);
  }, [items, id, t]);

  async function pay() {
    setBusy(true);
    try {
      const r = await api<{ order_id: string; code: string; status: string; redirect_url: string | null }>(
        `/v1/listings/${id}/promote/checkout`, { method: "POST", body: { items } });
      if (r.status === "paid") setDone(r.code);
      else if (r.redirect_url) window.location.href = r.redirect_url;
      else setPending({ order_id: r.order_id, code: r.code });
    } catch (e) {
      setQuoteError(e instanceof ApiError ? errorText(t, e) : t("errors.generic"));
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

  const activeOf = (key: string) => c.active.find((a) => a.product_key === key);
  const durationsFor = (p: PromoteCatalog["products"][number]) => c.durations.filter((d) => p.prices[d.key] !== undefined);

  return (
    <div className="space-y-8">
      <header>
        <p className="text-sm text-ink-soft">{t("eyebrow")}</p>
        <h1 className="mt-1 text-[30px] font-bold sm:text-[36px]">{t("title")}</h1>
        <p className="mt-1 text-ink-soft" dir="auto">{c.listing.title}</p>
        {isNew && <p className="mt-3 rounded-lg bg-trust-tint px-3 py-2 text-sm text-trust">{t("newListing")}</p>}
        {launchPct > 0 && (
          <p className="mt-3 inline-flex flex-wrap items-center gap-2 rounded-full bg-signal px-4 py-1.5 text-sm font-bold text-[#182033]">
            <Sparkles size={15} /> {t("launchBanner", { pct: launchPct, date: c.launch?.until ? new Date(c.launch.until).toLocaleDateString(locale) : "" })}
          </p>
        )}
      </header>

      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 space-y-10">
          {/* live preview: the seller's own card, wearing what they pick */}
          {c.card && <Preview catalog={c} tier={tier} ribbons={ribbons} flash={flashOn && flash ? { dur: flashDur, price: flashPrice } : null} />}

          {/* 1 — level */}
          <section aria-labelledby="lvl">
            <h2 id="lvl" className="text-xl font-bold">{t("levelTitle")}</h2>
            <p className="mt-1 text-sm text-ink-soft">{t("levelHint")}</p>
            <div className="mt-4 grid gap-4 sm:grid-cols-3">
              {tiers.filter((p) => p.key !== "halo").map((p) => {
                const on = tier === p.key;
                const from = Math.min(...Object.values(p.prices));
                return (
                  <button key={p.key} type="button" aria-pressed={on} onClick={() => setTier(on ? null : p.key)}
                          className={`relative overflow-hidden rounded-[var(--radius-card)] border-2 bg-surface p-5 pt-14 text-start transition ${on ? "border-cobalt shadow-[var(--shadow-float)]" : "border-line hover:border-line-strong"}`}>
                    <ToneRail tone={p.tone} />
                    <span className="absolute start-4 top-4"><TierPill tierKey={p.key} tone={p.tone} label={p.ribbon} /></span>
                    {on && <Check size={18} className="absolute end-4 top-4 text-cobalt" />}
                    <span className="block text-lg font-bold">{p.name}</span>
                    <span className="mt-1 block text-sm text-ink-soft">{p.description}</span>
                    <span className="mt-3 block text-sm tabular">{t("from")} {tag(from)}</span>
                    {activeOf(p.key) && <span className="mt-2 block text-xs font-semibold text-trust">{t("runningUntil", { date: new Date(activeOf(p.key)!.until).toLocaleDateString(locale) })}</span>}
                  </button>
                );
              })}
            </div>
            {tiers.filter((p) => p.key === "halo").map((p) => {
              const on = tier === p.key;
              return (
                <div key={p.key} className={`mt-4 ${on ? "halo-frame" : ""}`}>
                  <button type="button" aria-pressed={on} onClick={() => setTier(on ? null : p.key)}
                          className={`relative grid w-full gap-4 overflow-hidden rounded-[var(--radius-card)] bg-[#0f1626] p-6 text-start text-white sm:grid-cols-[1fr_auto] sm:items-center sm:p-8 ${on ? "" : "ring-1 ring-line hover:ring-line-strong"}`}>
                    <div aria-hidden className="pointer-events-none absolute -end-24 -top-24 h-64 w-64 rounded-full bg-[conic-gradient(#7b5cff,#2f6feb,#19c2b0,#f5c518,#ff5c8a,#7b5cff)] opacity-25 blur-2xl" />
                    <div className="relative">
                      <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-bold">
                        <Sparkles size={14} className="text-signal" /> {t("onlyOnVendii")}
                      </span>
                      <span className="display mt-3 block text-[28px] font-bold"><span className="halo-text-on-dark">{p.name}</span></span>
                      <span className="mt-2 block max-w-xl text-white/75">{p.description}</span>
                      <ul className="mt-4 grid gap-1.5 text-sm text-white/85 sm:grid-cols-2">
                        {["double_width", "pinned", "spotlight", "saved_search_push"].map((b) => (
                          <li key={b} className="flex items-center gap-2"><Check size={15} className="text-signal" /> {t(`benefit.${b}`)}</li>
                        ))}
                      </ul>
                    </div>
                    <div className="relative text-start sm:text-end">
                      <span className="block text-sm text-white/70">{t("from")}</span>
                      <span className="display text-[30px] font-bold tabular">{launchPct ? money(Math.round(Math.min(...Object.values(p.prices)) * (100 - launchPct) / 100)) : money(Math.min(...Object.values(p.prices)))}</span>
                      {launchPct > 0 && <s className="block text-sm text-white/60 tabular">{money(Math.min(...Object.values(p.prices)))}</s>}
                      {on && <span className="mt-2 flex items-center gap-1 text-sm font-semibold text-signal sm:justify-end"><Check size={16} /> {t("selected")}</span>}
                    </div>
                  </button>
                </div>
              );
            })}
            <Compare tiers={tiers} />
            {tier && (
              <Durations label={t("forHowLong")} options={durationsFor(tiers.find((p) => p.key === tier)!)} value={tierDur} onChange={setTierDur}
                         price={(k) => tag(tiers.find((p) => p.key === tier)!.prices[k]!)} />
            )}
          </section>

          {/* 2 — ribbons */}
          <section aria-labelledby="rib">
            <h2 id="rib" className="text-xl font-bold">{t("ribbonsTitle")}</h2>
            <p className="mt-1 text-sm text-ink-soft">{t("ribbonsHint", { n: c.rules.max_ribbons })} {t("ribbonsWhere")}</p>
            <div className="mt-4 grid gap-3 sm:grid-cols-2">
              {ribbonProducts.map((p) => {
                const on = p.key in ribbons;
                const full = !on && Object.keys(ribbons).length >= c.rules.max_ribbons;
                return (
                  <div key={p.key} className={`rounded-[var(--radius-card)] border-2 bg-surface p-4 transition ${on ? "border-cobalt" : "border-line"} ${full ? "opacity-50" : ""}`}>
                    <button type="button" disabled={full} aria-pressed={on} className="flex w-full items-center gap-3 text-start"
                            onClick={() => setRibbons((r) => { const n = { ...r }; if (on) delete n[p.key]; else n[p.key] = "7d"; return n; })}>
                      <RibbonTag tone={p.tone} label={p.ribbon} />
                      <span className="ms-auto text-sm text-ink-soft tabular">{t("from")} {tag(Math.min(...Object.values(p.prices)))}</span>
                      <span className={`flex h-5 w-5 items-center justify-center rounded-md border ${on ? "border-cobalt bg-cobalt text-on-cobalt" : "border-line-strong"}`}>{on && <Check size={14} />}</span>
                    </button>
                    {t.has(`ribbonWhy.${p.key}`) && <p className="mt-2 text-sm text-ink-soft">{t(`ribbonWhy.${p.key}`)}</p>}
                    {on && (
                      <Durations compact options={durationsFor(p)} value={ribbons[p.key]!} price={(k) => tag(p.prices[k]!)}
                                 onChange={(d) => setRibbons((r) => ({ ...r, [p.key]: d }))} />
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          {/* 3 — flash deal */}
          {flash && c.listing.price_amount ? (
            <section aria-labelledby="fl" className={`rounded-[var(--radius-card)] border-2 p-5 transition ${flashOn ? "border-signal bg-signal-tint" : "border-line bg-surface"}`}>
              <div className="flex items-start gap-3">
                <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-signal text-[#182033]"><Zap size={20} fill="currentColor" /></span>
                <div className="min-w-0 flex-1">
                  <h2 id="fl" className="text-xl font-bold">{flash.name}</h2>
                  <p className="text-sm text-ink-soft">{flash.description}</p>
                </div>
                <button type="button" role="switch" aria-checked={flashOn} onClick={() => setFlashOn((v) => !v)}
                        className={`relative mt-1 h-7 w-12 shrink-0 rounded-full transition-colors ${flashOn ? "bg-cobalt" : "bg-line-strong"}`}>
                  <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all ${flashOn ? "start-6" : "start-1"}`} />
                </button>
              </div>
              {flashOn && (
                <div className="mt-4 grid gap-4 sm:grid-cols-2">
                  <label className="block">
                    <span className="label">{t("flashPrice")}</span>
                    <input className="field tabular" inputMode="decimal" value={flashPrice} onChange={(e) => setFlashPrice(e.target.value)}
                           placeholder={formatMoney({ amount: Math.floor(c.listing.price_amount * 0.9), currency: listingCurrency }, locale) ?? ""} />
                    <span className="hint block">{t("flashHint", { pct: c.rules.flash_min_discount_pct, now: formatMoney({ amount: c.listing.price_amount, currency: listingCurrency }, locale) ?? "" })}</span>
                  </label>
                  <Durations label={t("forHowLong")} options={durationsFor(flash)} value={flashDur} onChange={setFlashDur}
                             price={(k) => tag(flash.prices[k]!)} />
                </div>
              )}
            </section>
          ) : null}

          {/* 4 — social media */}
          {socials.length > 0 && (
            <section aria-labelledby="soc">
              <h2 id="soc" className="flex items-center gap-2 text-xl font-bold"><Megaphone size={20} className="text-cobalt" /> {t("socialTitle")}</h2>
              <p className="mt-1 text-sm text-ink-soft">{t("socialHint")}</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                {socials.map((p) => {
                  const on = social === p.key;
                  return (
                    <button key={p.key} type="button" aria-pressed={on} onClick={() => setSocial(on ? null : p.key)}
                            className={`rounded-[var(--radius-card)] border-2 bg-surface p-4 text-start transition ${on ? "border-cobalt shadow-[var(--shadow-float)]" : "border-line hover:border-line-strong"}`}>
                      <span className="flex items-center gap-2">
                        {(p.channels ?? []).map((ch) => <ChannelDot key={ch} channel={ch} />)}
                        {on && <Check size={18} className="ms-auto text-cobalt" />}
                      </span>
                      <span className="mt-2 block font-bold">{p.name}</span>
                      <span className="block text-sm text-ink-soft">{p.description}</span>
                      {(p.includes ?? []).length > 0 && (
                        <ul className="mt-2 space-y-1 text-xs text-ink-soft">{p.includes!.map((x) => <li key={x} className="flex gap-1.5"><Check size={13} className="mt-0.5 shrink-0 text-trust" />{x}</li>)}</ul>
                      )}
                      <span className="mt-2 block text-sm tabular">{t("from")} {tag(Math.min(...Object.values(p.prices)))}</span>
                    </button>
                  );
                })}
              </div>
              {social && (
                <>
                  <Durations label={t("forHowLong")} options={durationsFor(socials.find((p) => p.key === social)!)} value={socialDur}
                             onChange={setSocialDur} price={(k) => tag(socials.find((p) => p.key === social)!.prices[k]!)} />
                  {t.has(`socialPlan.${socialDur}`) && (
                    <p className="mt-3 rounded-lg bg-canvas px-3 py-2 text-sm"><b>{t("socialPlanTitle")}</b> {t(`socialPlan.${socialDur}`)}
                      {social === "social_tiktok" || social === "social_all" ? ` ${t("socialPlanVideo")}` : ""}</p>
                  )}
                </>
              )}
            </section>
          )}
        </div>

        {/* summary */}
        <aside className="card space-y-4 p-6 lg:sticky lg:top-24">
          <h2 className="text-lg font-bold">{t("summary")}</h2>
          {!items.length && <p className="text-sm text-ink-soft">{t("pickSomething")}</p>}
          {quote && (
            <dl className="space-y-2 text-sm">
              {quote.lines.map((ln) => {
                const p = c.products.find((x) => x.key === ln.product_key);
                return (
                  <div key={ln.product_key} className="flex justify-between gap-3">
                    <dt className="text-ink-soft">{p?.name} <span className="text-ink-faint">· {c.durations.find((d) => d.key === ln.duration_key)?.label}</span></dt>
                    <dd className="tabular">{money(ln.amount, quote.currency)}</dd>
                  </div>
                );
              })}
              {quote.discount > 0 && (
                <div className="flex justify-between text-trust">
                  <dt>{launchPct && quote.discount >= Math.floor(quote.subtotal * launchPct / 100) ? t("launchDiscount", { pct: launchPct }) : t("bundle", { pct: c.rules.bundle_discount_pct })}</dt>
                  <dd className="tabular">−{money(quote.discount, quote.currency)}</dd>
                </div>
              )}
              <div className="flex items-baseline justify-between border-t border-line pt-3">
                <dt className="font-semibold">{t("total")}</dt>
                <dd className="display text-[28px] font-bold tabular">{money(quote.total, quote.currency)}</dd>
              </div>
            </dl>
          )}
          {quoteError && <p className="rounded-lg bg-danger-tint p-3 text-sm text-danger" role="alert">{quoteError}</p>}
          {pending ? (
            <div className="space-y-2 rounded-[var(--radius-control)] bg-signal-tint p-3">
              <p className="text-sm">{t("testMode", { code: pending.code })}</p>
              <button className="btn-dark w-full" disabled={busy} onClick={() => void payTest()}>
                {busy ? <Loader2 size={16} className="animate-spin" /> : <CreditCard size={16} />} {t("payTest")}
              </button>
            </div>
          ) : (
            <button className="btn-primary w-full" disabled={!quote || busy} onClick={() => void pay()}>
              {busy ? <Loader2 size={16} className="animate-spin" /> : <CreditCard size={16} />} {t("pay")}
            </button>
          )}
          <p className="text-xs text-ink-soft">{t("terms")}</p>
          {isNew && <Link href={`/l/${c.listing.code}`} className="btn-ghost w-full">{t("skip")}</Link>}
        </aside>
      </div>
    </div>
  );
}

function Durations({ options, value, onChange, price, label, compact = false }: {
  options: { key: string; label: string }[]; value: string; onChange(v: string): void; price(k: string): ReactNode;
  label?: string; compact?: boolean;
}) {
  return (
    <div className={compact ? "mt-3" : "mt-5"}>
      {label && <p className="label">{label}</p>}
      <div role="radiogroup" className={`grid gap-2 ${compact ? "grid-cols-3 sm:grid-cols-5" : "grid-cols-2 sm:grid-cols-5"}`}>
        {options.map((d) => (
          <button key={d.key} type="button" role="radio" aria-checked={value === d.key} onClick={() => onChange(d.key)}
                  className={`rounded-[var(--radius-control)] border px-2 py-2 text-center transition ${value === d.key ? "border-cobalt bg-cobalt-tint" : "border-line hover:border-line-strong"}`}>
            <span className="block text-sm font-semibold">{d.label}</span>
            <span className="block text-xs text-ink-soft tabular">{price(d.key)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** The seller's card as buyers will see it, with the level, ribbons and flash deal being picked. */
function Preview({ catalog: c, tier, ribbons, flash }: {
  catalog: PromoteCatalog; tier: string | null; ribbons: Record<string, string>; flash: { dur: string; price: string } | null;
}) {
  const t = useTranslations("promote");
  const tc = useTranslations("card");
  const tx = useTranslations("tx");
  const tp = useTranslations("period");
  const tl = useTranslations("listing");
  const locale = useLocale();
  const labels: CardLabels = useMemo(() => ({
    tx: { sale: tx("sale"), rent_long: tx("rent_long"), rent_short: tx("rent_short"), job: tx("job") },
    period: Object.fromEntries(["once", "month", "night", "week", "day", "year", "hour"].map((p) => [p, tp(p)])),
    priceOnRequest: tl("priceOnRequest"), promoted: tc("promoted"), flash: tc("flash"), endsIn: tc("endsIn"), halo: tc("halo"),
    photoOf: tc.raw("photoOf") as string, views: tc.raw("views") as string,
  }), [tx, tp, tl, tc]);
  const card = c.card!;
  const hours = (k: string) => c.durations.find((d) => d.key === k)?.hours ?? 24;
  const tp_ = c.products.find((p) => p.key === tier);
  const listingCurrency = c.listing.price_currency ?? "EUR";
  const flashMinor = flash?.price ? toMinor(flash.price, listingCurrency) : null;
  const promo: Promo = {
    tier: tp_ ? { key: tp_.key, level: tp_.level ?? 1, tone: tp_.tone, text: { [locale]: tp_.ribbon }, until: new Date(Date.now() + 7 * 864e5).toISOString() } : null,
    ribbons: Object.keys(ribbons).map((k) => c.products.find((p) => p.key === k)).filter(Boolean)
      .map((p) => ({ key: p!.key, tone: p!.tone, text: { [locale]: p!.ribbon } })),
    flash: flash && c.listing.price_amount && flashMinor && flashMinor < c.listing.price_amount
      ? { price_amount: flashMinor, original_amount: c.listing.price_amount, currency: listingCurrency,
          until: new Date(Date.now() + hours(flash.dur) * 36e5).toISOString() } : null,
  };
  const halo = tier === "halo";
  return (
    <section aria-labelledby="pv" className="rounded-[var(--radius-card)] bg-canvas p-4 sm:p-5">
      <h2 id="pv" className="flex items-center gap-2 font-bold"><Eye size={18} className="text-cobalt" /> {t("previewTitle")}</h2>
      <p className="mt-0.5 text-sm text-ink-soft">{t("previewHint")}</p>
      <div className={`pointer-events-none mt-4 ${halo ? "" : "max-w-[320px]"}`} aria-hidden>
        <Card item={{ ...card, promo }} locale={locale} labels={labels} />
      </div>
    </section>
  );
}

/** What each level gives, side by side, with its colour. */
function Compare({ tiers }: { tiers: PromoteCatalog["products"] }) {
  const t = useTranslations("promote");
  const rows = ["rank_boost", "ribbon", "highlight", "homepage", "pinned", "double_width", "spotlight", "saved_search_push"];
  if (!tiers.length) return null;
  return (
    <details className="mt-5 overflow-hidden rounded-[var(--radius-card)] border border-line bg-surface">
      <summary className="cursor-pointer select-none px-4 py-3 font-semibold text-cobalt">{t("compareTitle")}</summary>
      <div className="overflow-x-auto border-t border-line">
        <table className="w-full min-w-[560px] text-sm">
          <thead>
            <tr className="border-b border-line">
              <th className="px-4 py-3 text-start font-semibold text-ink-soft">{t("compareWhat")}</th>
              {tiers.map((p) => (
                <th key={p.key} className="px-2 py-3 text-center"><span className="inline-flex"><TierPill tierKey={p.key} tone={p.tone} label={p.ribbon || p.name} /></span></th>
              ))}
            </tr>
          </thead>
          <tbody>
            <tr className="border-b border-line bg-canvas/60">
              <td className="px-4 py-2 text-ink-soft">{t("compareColour")}</td>
              {tiers.map((p) => <td key={p.key} className="px-2 py-2 text-center text-xs">{t.has(`tone.${p.tone}`) ? t(`tone.${p.tone}`) : p.tone}</td>)}
            </tr>
            {rows.map((r) => (
              <tr key={r} className="border-b border-line last:border-0">
                <td className="px-4 py-2">{t(`benefit.${r}`)}</td>
                {tiers.map((p) => (
                  <td key={p.key} className="px-2 py-2 text-center">
                    {p.benefits.includes(r) ? <Check size={17} className="mx-auto text-trust" /> : <Minus size={15} className="mx-auto text-ink-faint" />}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

function ChannelDot({ channel }: { channel: string }) {
  const style: Record<string, string> = { facebook: "bg-[#1877f2]", instagram: "bg-gradient-to-br from-[#f58529] via-[#dd2a7b] to-[#8134af]", tiktok: "bg-[#111]" };
  const letter: Record<string, string> = { facebook: "f", instagram: "IG", tiktok: "TT" };
  return <span title={channel} className={`inline-flex h-7 min-w-7 items-center justify-center rounded-full px-1.5 text-[11px] font-bold text-white ${style[channel] ?? "bg-ink"}`}>{letter[channel] ?? channel}</span>;
}

function errorText(t: ReturnType<typeof useTranslations>, e: ApiError): string {
  const code = e.problem.code ?? "";
  return t.has(`errors.${code}`) ? t(`errors.${code}`) : e.problem.title;
}
