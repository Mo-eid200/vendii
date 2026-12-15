"use client";

import { Check, Eye, Megaphone, Minus, Sparkles, Zap } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useMemo, type ReactNode } from "react";
import { ListingCard as Card, type CardLabels } from "@/components/ListingCard";
import { RibbonTag, TierPill, ToneRail } from "@/components/PromoBadges";
import { formatMoney, toMinor } from "@/lib/format";
import type { ListingCard, Promo, PromoteCatalog } from "@/lib/types";

/** What the seller is picking. The same shape on the sell page (before publishing) and the promote page. */
export interface PromoSelection {
  tier: string | null;
  tierDur: string;
  ribbons: Record<string, string>;  // key → duration
  flashOn: boolean;
  flashDur: string;
  flashPrice: string;
  social: string | null;
  socialDur: string;
}

export const EMPTY_SELECTION: PromoSelection = {
  tier: null, tierDur: "7d", ribbons: {}, flashOn: false, flashDur: "3d", flashPrice: "", social: null, socialDur: "7d",
};

export type PromoOffer = Pick<PromoteCatalog, "currency" | "durations" | "products" | "rules" | "launch" | "payments_open" | "vat"> & {
  active?: PromoteCatalog["active"];
};

export type PromoItem = { product_key: string; duration_key: string; flash_price?: number };

type ListingPrice = { amount: number | null; currency: string };

/** A flash deal counts only once its price is filled in and low enough; until then it is simply left out. */
export function flashCheck(sel: PromoSelection, offer: PromoOffer | undefined, listing: ListingPrice):
  { state: "off" | "need_price" | "too_high" | "ok"; minor: number | null } {
  if (!sel.flashOn || !offer?.products.some((p) => p.kind === "flash") || !listing.amount) return { state: "off", minor: null };
  const minor = sel.flashPrice.trim() ? toMinor(sel.flashPrice, listing.currency) : null;
  if (!minor || minor <= 0) return { state: "need_price", minor: null };
  const ceiling = Math.floor(listing.amount * (100 - offer.rules.flash_min_discount_pct) / 100);
  return minor > ceiling ? { state: "too_high", minor } : { state: "ok", minor };
}

/** The order lines the server prices (and later charges): only the parts that are complete. */
export function selectionItems(sel: PromoSelection, offer: PromoOffer | undefined, listing: ListingPrice): PromoItem[] {
  const out: PromoItem[] = [];
  if (sel.tier) out.push({ product_key: sel.tier, duration_key: sel.tierDur });
  for (const [k, d] of Object.entries(sel.ribbons)) out.push({ product_key: k, duration_key: d });
  const flash = offer?.products.find((p) => p.kind === "flash");
  const fc = flashCheck(sel, offer, listing);
  if (flash && fc.state === "ok") out.push({ product_key: flash.key, duration_key: sel.flashDur, flash_price: fc.minor! });
  if (sel.social) out.push({ product_key: sel.social, duration_key: sel.socialDur });
  return out;
}

export type PartKey = "tier" | "ribbons" | "flash" | "social";
export interface LocalQuote {
  currency: string;
  parts: { key: PartKey; lines: { product_key: string; duration_key: string; amount: number }[]; amount: number }[];
  subtotal: number; discount: number; discountKind: "launch" | "bundle" | null; total: number;
}

/** The calculator, right in the page: same rules as the server (a launch offer or the bundle discount, the larger). */
export function localQuote(sel: PromoSelection, offer: PromoOffer, listing: ListingPrice): LocalQuote {
  const kindOf = (key: string) => offer.products.find((p) => p.key === key)?.kind;
  const priceOf = (key: string, dur: string) => offer.products.find((p) => p.key === key)?.prices[dur] ?? 0;
  const parts: LocalQuote["parts"] = (["tier", "ribbons", "flash", "social"] as PartKey[]).map((key) => ({ key, lines: [], amount: 0 }));
  for (const it of selectionItems(sel, offer, listing)) {
    const k = kindOf(it.product_key);
    const part = parts.find((p) => p.key === (k === "tier" ? "tier" : k === "ribbon" ? "ribbons" : k === "flash" ? "flash" : "social"))!;
    const amount = priceOf(it.product_key, it.duration_key);
    part.lines.push({ product_key: it.product_key, duration_key: it.duration_key, amount });
    part.amount += amount;
  }
  const subtotal = parts.reduce((n, p) => n + p.amount, 0);
  const count = parts.reduce((n, p) => n + p.lines.length, 0);
  const tierOn = parts[0]!.lines.length > 0;
  const bundle = tierOn && count > 1 ? Math.floor((subtotal - parts[0]!.amount) / 10) : 0;
  const launch = Math.floor(subtotal * (offer.launch?.pct ?? 0) / 100);
  const discount = Math.max(bundle, launch);
  return { currency: offer.currency ?? "EUR", parts: parts.filter((p) => p.lines.length), subtotal, discount,
           discountKind: discount === 0 ? null : launch >= bundle ? "launch" : "bundle", total: subtotal - discount };
}

/**
 * The coloured options: level (Featured / Premium / Top, and Halo), ribbons, flash deal, social media; each with
 * its own duration, prices shown with the launch offer, a live preview of the card wearing them, and what each
 * colour and ribbon is for.
 */
export function PromoPicker({ offer, value, onChange, card, listingPrice, compact = false }: {
  offer: PromoOffer; value: PromoSelection; onChange(v: PromoSelection): void; card: ListingCard | null;
  listingPrice: ListingPrice; compact?: boolean;
}) {
  const t = useTranslations("promote");
  const locale = useLocale();
  const set = (patch: Partial<PromoSelection>) => onChange({ ...value, ...patch });
  const money = (v: number) => formatMoney({ amount: v, currency: offer.currency ?? "EUR" }, locale) ?? "";
  const tiers = offer.products.filter((p) => p.kind === "tier");
  const ribbonProducts = offer.products.filter((p) => p.kind === "ribbon");
  const flash = offer.products.find((p) => p.kind === "flash");
  const socials = offer.products.filter((p) => p.kind === "social");
  const launchPct = offer.launch?.pct ?? 0;
  const after = (v: number) => Math.round(v * (100 - launchPct) / 100);
  const tag = (v: number): ReactNode => launchPct
    ? <span className="inline-flex flex-wrap items-baseline gap-x-1.5"><s className="text-ink-faint">{money(v)}</s><b className="text-trust">{money(after(v))}</b></span>
    : money(v);
  const durationsFor = (p: PromoOffer["products"][number]) => offer.durations.filter((d) => p.prices[d.key] !== undefined);
  const activeOf = (key: string) => offer.active?.find((a) => a.product_key === key);
  const { tier, ribbons, social } = value;
  const fc = flashCheck(value, offer, listingPrice);
  const lq = localQuote(value, offer, listingPrice);
  // What each part costs after the launch offer (the calculator shows the exact total with all discounts).
  const partAmount = (key: PartKey) => {
    const p = lq.parts.find((x) => x.key === key);
    return p ? after(p.amount) : null;
  };

  return (
    <div className={compact ? "space-y-8" : "space-y-10"}>
      {launchPct > 0 && (
        <p className="inline-flex flex-wrap items-center gap-2 rounded-full bg-signal px-4 py-1.5 text-sm font-bold text-[#182033]">
          <Sparkles size={15} /> {t("launchBanner", { pct: launchPct, date: offer.launch?.until ? new Date(offer.launch.until).toLocaleDateString(locale) : "" })}
        </p>
      )}

      <HowItWorks launchPct={launchPct} />

      {card && <Preview offer={offer} card={card} value={value} listingPrice={listingPrice} />}

      {/* 1 — level */}
      <Part n={1} id="lvl" amount={partAmount("tier")} money={money}>
        <h3 id="lvl" className="text-xl font-bold">{t("levelTitle")}</h3>
        <p className="mt-1 text-sm text-ink-soft">{t("levelHint")}</p>
        <p className="mt-2 rounded-lg bg-cobalt-tint px-3 py-2 text-sm"><b>{t("simple.label")}</b> {t("simple.level")}</p>
        <div className="mt-4 grid gap-4 sm:grid-cols-3">
          {tiers.filter((p) => p.key !== "halo").map((p) => {
            const on = tier === p.key;
            const from = Math.min(...Object.values(p.prices));
            return (
              <button key={p.key} type="button" aria-pressed={on} onClick={() => set({ tier: on ? null : p.key })}
                      className={`relative overflow-hidden rounded-[var(--radius-card)] border-2 bg-surface p-5 pt-14 text-start transition ${on ? "border-cobalt shadow-[var(--shadow-float)]" : "border-line hover:border-line-strong"}`}>
                <ToneRail tone={p.tone} />
                <span className="absolute start-4 top-4"><TierPill tierKey={p.key} tone={p.tone} label={p.ribbon} /></span>
                {on && <Check size={18} className="absolute end-4 top-4 text-cobalt" />}
                <span className="block text-lg font-bold">{p.name}</span>
                <span className="mt-1 block text-sm text-ink-soft">{p.description}</span>
                {t.has(`tone.${p.tone}`) && <span className="mt-2 block text-xs text-ink-faint">{t("compareColour")}: {t(`tone.${p.tone}`)}</span>}
                <span className="mt-3 block text-sm tabular">{t("from")} {tag(from)}</span>
                {activeOf(p.key) && <span className="mt-2 block text-xs font-semibold text-trust">{t("runningUntil", { date: new Date(activeOf(p.key)!.until).toLocaleDateString(locale) })}</span>}
              </button>
            );
          })}
        </div>
        {tiers.filter((p) => p.key === "halo").map((p) => {
          const on = tier === p.key;
          const from = Math.min(...Object.values(p.prices));
          return (
            <div key={p.key} className={`mt-4 ${on ? "halo-frame" : ""}`}>
              <button type="button" aria-pressed={on} onClick={() => set({ tier: on ? null : p.key })}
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
                  <span className="display text-[30px] font-bold tabular">{money(launchPct ? after(from) : from)}</span>
                  {launchPct > 0 && <s className="block text-sm text-white/60 tabular">{money(from)}</s>}
                  {on && <span className="mt-2 flex items-center gap-1 text-sm font-semibold text-signal sm:justify-end"><Check size={16} /> {t("selected")}</span>}
                </div>
              </button>
            </div>
          );
        })}
        <Compare tiers={tiers} />
        {tier && tiers.find((p) => p.key === tier) && (
          <Durations label={t("forHowLong")} options={durationsFor(tiers.find((p) => p.key === tier)!)} value={value.tierDur}
                     onChange={(d) => set({ tierDur: d })} price={(k) => tag(tiers.find((p) => p.key === tier)!.prices[k]!)} />
        )}
      </Part>

      {/* 2 — ribbons */}
      {ribbonProducts.length > 0 && (
        <Part n={2} id="rib" amount={partAmount("ribbons")} money={money}>
          <h3 id="rib" className="text-xl font-bold">{t("ribbonsTitle")}</h3>
          <p className="mt-1 text-sm text-ink-soft">{t("ribbonsHint", { n: offer.rules.max_ribbons })} {t("ribbonsWhere")}</p>
          <p className="mt-2 rounded-lg bg-cobalt-tint px-3 py-2 text-sm"><b>{t("simple.label")}</b> {t("simple.ribbons")}</p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {ribbonProducts.map((p) => {
              const on = p.key in ribbons;
              const full = !on && Object.keys(ribbons).length >= offer.rules.max_ribbons;
              return (
                <div key={p.key} className={`rounded-[var(--radius-card)] border-2 bg-surface p-4 transition ${on ? "border-cobalt" : "border-line"} ${full ? "opacity-50" : ""}`}>
                  <button type="button" disabled={full} aria-pressed={on} className="block w-full text-start"
                          onClick={() => { const n = { ...ribbons }; if (on) delete n[p.key]; else n[p.key] = "7d"; set({ ribbons: n }); }}>
                    <span className="flex items-start justify-between gap-3">
                      <RibbonTag tone={p.tone} label={p.ribbon} />
                      <span className={`flex h-5 w-5 shrink-0 items-center justify-center rounded-md border ${on ? "border-cobalt bg-cobalt text-on-cobalt" : "border-line-strong"}`}>{on && <Check size={14} />}</span>
                    </span>
                    <span className="mt-2 block text-sm tabular text-ink-soft">{t("from")} {tag(Math.min(...Object.values(p.prices)))}</span>
                  </button>
                  {t.has(`ribbonWhy.${p.key}`) && <p className="mt-2 text-sm text-ink-soft">{t(`ribbonWhy.${p.key}`)}</p>}
                  {on && (
                    <Durations compact options={durationsFor(p)} value={ribbons[p.key]!} price={(k) => tag(p.prices[k]!)}
                               onChange={(d) => set({ ribbons: { ...ribbons, [p.key]: d } })} />
                  )}
                </div>
              );
            })}
          </div>
        </Part>
      )}

      {/* 3 — flash deal */}
      {flash && listingPrice.amount ? (
        <Part n={3} id="fl" amount={partAmount("flash")} money={money} tone={value.flashOn ? "signal" : undefined}>
          <div className="flex items-start gap-3">
            <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-signal text-[#182033]"><Zap size={20} fill="currentColor" /></span>
            <div className="min-w-0 flex-1">
              <h3 id="fl" className="text-xl font-bold">{flash.name}</h3>
              <p className="text-sm text-ink-soft">{flash.description}</p>
              <p className="mt-1 text-sm"><b>{t("simple.label")}</b> {t("simple.flash")}</p>
            </div>
            <button type="button" role="switch" aria-checked={value.flashOn} aria-labelledby="fl" onClick={() => set({ flashOn: !value.flashOn })}
                    className={`relative mt-1 h-7 w-12 shrink-0 rounded-full transition-colors ${value.flashOn ? "bg-cobalt" : "bg-line-strong"}`}>
              <span className={`absolute top-1 h-5 w-5 rounded-full bg-white shadow transition-all ${value.flashOn ? "start-6" : "start-1"}`} />
            </button>
          </div>
          {value.flashOn && (
            <div className="mt-4 space-y-4">
              <label className="block max-w-sm">
                <span className="label">{t("flashPrice")}</span>
                <input className="field tabular" inputMode="decimal" value={value.flashPrice} onChange={(e) => set({ flashPrice: e.target.value })}
                       placeholder={formatMoney({ amount: Math.floor(listingPrice.amount * 0.9), currency: listingPrice.currency }, locale) ?? ""} />
                <span className="hint block">{t("flashHint", { pct: offer.rules.flash_min_discount_pct, now: formatMoney({ amount: listingPrice.amount, currency: listingPrice.currency }, locale) ?? "" })}</span>
              </label>
              <Durations label={t("forHowLong")} options={durationsFor(flash)} value={value.flashDur} onChange={(d) => set({ flashDur: d })}
                         price={(k) => tag(flash.prices[k]!)} />
              {fc.state === "need_price" && <p className="text-sm font-semibold text-[#a06700]">{t("flashNeedPrice")}</p>}
              {fc.state === "too_high" && <p className="text-sm font-semibold text-danger">{t("flashTooHigh", { pct: offer.rules.flash_min_discount_pct })}</p>}
            </div>
          )}
        </Part>
      ) : null}

      {/* 4 — social media */}
      {socials.length > 0 && (
        <Part n={flash && listingPrice.amount ? 4 : 3} id="soc" amount={partAmount("social")} money={money}>
          <h3 id="soc" className="flex items-center gap-2 text-xl font-bold"><Megaphone size={20} className="text-cobalt" /> {t("socialTitle")}</h3>
          <p className="mt-1 text-sm text-ink-soft">{t("socialHint")}</p>
          <p className="mt-2 rounded-lg bg-cobalt-tint px-3 py-2 text-sm"><b>{t("simple.label")}</b> {t("simple.social")}</p>
          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            {socials.map((p) => {
              const on = social === p.key;
              return (
                <button key={p.key} type="button" aria-pressed={on} onClick={() => set({ social: on ? null : p.key })}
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
          {social && socials.find((p) => p.key === social) && (
            <>
              <Durations label={t("forHowLong")} options={durationsFor(socials.find((p) => p.key === social)!)} value={value.socialDur}
                         onChange={(d) => set({ socialDur: d })} price={(k) => tag(socials.find((p) => p.key === social)!.prices[k]!)} />
              {t.has(`socialPlan.${value.socialDur}`) && (
                <p className="mt-3 rounded-lg bg-canvas px-3 py-2 text-sm"><b>{t("socialPlanTitle")}</b> {t(`socialPlan.${value.socialDur}`)}
                  {social === "social_tiktok" || social === "social_all" ? ` ${t("socialPlanVideo")}` : ""}</p>
              )}
            </>
          )}
        </Part>
      )}
    </div>
  );
}

/** One part of the offer, in its own box: number, what it costs on its own right now (or "not added"). */
function Part({ n, id, amount, money, tone, children }: {
  n: number; id: string; amount: number | null; money(v: number): string; tone?: "signal"; children: ReactNode;
}) {
  const t = useTranslations("promote");
  return (
    <section aria-labelledby={id}
             className={`rounded-[var(--radius-card)] border-2 p-4 transition-colors sm:p-6 ${tone === "signal" ? "border-signal bg-signal-tint" : amount !== null ? "border-cobalt/60 bg-surface" : "border-line bg-surface"}`}>
      <div className="mb-4 flex items-center gap-3 border-b border-line pb-3">
        <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-bold ${amount !== null ? "bg-cobalt text-on-cobalt" : "bg-ink/10 text-ink-soft"}`}>
          {amount !== null ? <Check size={16} /> : n}
        </span>
        <span className="text-xs font-bold uppercase tracking-wider text-ink-faint">{t("partOf", { n })}</span>
        <span className={`ms-auto rounded-full px-3 py-1 text-sm font-semibold tabular ${amount !== null ? "bg-cobalt-tint text-cobalt" : "bg-ink/5 text-ink-faint"}`}>
          {amount !== null ? t("partCost", { amount: money(amount) }) : t("partNone")}
        </span>
      </div>
      {children}
    </section>
  );
}

/** The calculator: updates with every pick. One block per part, then the discount and the total. */
export function PromoSummary({ offer, selection, listingPrice, empty }: {
  offer: PromoOffer; selection: PromoSelection; listingPrice: ListingPrice; empty?: ReactNode;
}) {
  const t = useTranslations("promote");
  const locale = useLocale();
  const q = localQuote(selection, offer, listingPrice);
  if (!q.parts.length) return <>{empty ?? <p className="text-sm text-ink-soft">{t("pickSomething")}</p>}</>;
  const money = (v: number) => formatMoney({ amount: v, currency: q.currency }, locale) ?? "";
  return (
    <dl className="space-y-3 text-sm">
      {q.parts.map((part) => (
        <div key={part.key} className="rounded-lg bg-surface px-3 py-2">
          <dt className="mb-1 text-xs font-bold uppercase tracking-wider text-ink-faint">{t(`partName.${part.key}`)}</dt>
          {part.lines.map((ln) => {
            const p = offer.products.find((x) => x.key === ln.product_key);
            return (
              <dd key={ln.product_key} className="flex justify-between gap-3">
                <span className="text-ink-soft">{p?.name} <span className="text-ink-faint">· {offer.durations.find((d) => d.key === ln.duration_key)?.label}</span></span>
                <span className="tabular">{money(ln.amount)}</span>
              </dd>
            );
          })}
        </div>
      ))}
      {q.discount > 0 && (
        <div className="flex justify-between px-3 text-trust">
          <dt>{q.discountKind === "launch" ? t("launchDiscount", { pct: offer.launch?.pct ?? 0 }) : t("bundle", { pct: offer.rules.bundle_discount_pct })}</dt>
          <dd className="tabular">−{money(q.discount)}</dd>
        </div>
      )}
      <div className="flex items-baseline justify-between border-t border-line px-3 pt-3">
        <dt className="font-semibold">{t("total")}</dt>
        <dd className="display text-[28px] font-bold tabular">{money(q.total)}</dd>
      </div>
      {offer.vat && offer.vat.pct > 0 && (
        <p className="px-3 text-end text-xs text-ink-soft">
          {t("vatIncluded", { pct: offer.vat.pct, amount: money(q.total - Math.round((q.total * 100) / (100 + offer.vat.pct))) })}
        </p>
      )}
    </dl>
  );
}

/** Three steps in plain words, and how to read the prices. */
function HowItWorks({ launchPct }: { launchPct: number }) {
  const t = useTranslations("promote.how");
  const steps = [
    { n: 1, title: t("s1"), body: t("s1b") },
    { n: 2, title: t("s2"), body: t("s2b") },
    { n: 3, title: t("s3"), body: t("s3b") },
  ];
  return (
    <section aria-labelledby="how" className="rounded-[var(--radius-card)] border border-line bg-surface p-4 sm:p-5">
      <h3 id="how" className="font-bold">{t("title")}</h3>
      <ol className="mt-3 grid gap-3 sm:grid-cols-3">
        {steps.map((s) => (
          <li key={s.n} className="flex gap-3">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-cobalt text-sm font-bold text-on-cobalt">{s.n}</span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold">{s.title}</span>
              <span className="block text-sm text-ink-soft">{s.body}</span>
            </span>
          </li>
        ))}
      </ol>
      {launchPct > 0 && (
        <p className="mt-3 flex flex-wrap items-center gap-x-2 gap-y-1 border-t border-line pt-3 text-sm text-ink-soft">
          <s className="text-ink-faint">€10</s> <b className="text-trust">€5</b> {t("priceKey", { pct: launchPct })}
        </p>
      )}
      <p className="mt-2 text-sm text-ink-soft">{t("tip")}</p>
    </section>
  );
}

function Durations({ options, value, onChange, price, label, compact = false }: {
  options: { key: string; label: string }[]; value: string; onChange(v: string): void; price(k: string): ReactNode;
  label?: string; compact?: boolean;
}) {
  return (
    <div className={compact ? "mt-3" : "mt-5"}>
      {label && <p className="label">{label}</p>}
      <div role="radiogroup" className={`grid gap-2 ${compact ? "grid-cols-[repeat(auto-fill,minmax(92px,1fr))]" : "grid-cols-[repeat(auto-fill,minmax(110px,1fr))]"}`}>
        {options.map((d) => (
          <button key={d.key} type="button" role="radio" aria-checked={value === d.key} onClick={() => onChange(d.key)}
                  className={`min-w-0 rounded-[var(--radius-control)] border px-2 py-2 text-center transition ${value === d.key ? "border-cobalt bg-cobalt-tint" : "border-line hover:border-line-strong"}`}>
            <span className="block text-sm font-semibold">{d.label}</span>
            <span className="mt-0.5 block text-xs leading-tight text-ink-soft tabular">{price(d.key)}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

/** The seller's card as buyers will see it, wearing the level, ribbons and flash deal being picked. */
function Preview({ offer, card, value, listingPrice }: {
  offer: PromoOffer; card: ListingCard; value: PromoSelection; listingPrice: { amount: number | null; currency: string };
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
    photoOf: tc.raw("photoOf") as string, views: tc.raw("views") as string, also: tc.raw("also") as string,
  }), [tx, tp, tl, tc]);
  const hours = (k: string) => offer.durations.find((d) => d.key === k)?.hours ?? 24;
  const tierP = offer.products.find((p) => p.key === value.tier);
  const flashMinor = value.flashOn && value.flashPrice ? toMinor(value.flashPrice, listingPrice.currency) : null;
  const promo: Promo = {
    tier: tierP ? { key: tierP.key, level: tierP.level ?? 1, tone: tierP.tone, text: { [locale]: tierP.ribbon }, until: new Date(Date.now() + 7 * 864e5).toISOString() } : null,
    ribbons: Object.keys(value.ribbons).map((k) => offer.products.find((p) => p.key === k)).filter(Boolean)
      .map((p) => ({ key: p!.key, tone: p!.tone, text: { [locale]: p!.ribbon } })),
    flash: listingPrice.amount && flashMinor && flashMinor < listingPrice.amount
      ? { price_amount: flashMinor, original_amount: listingPrice.amount, currency: listingPrice.currency,
          until: new Date(Date.now() + hours(value.flashDur) * 36e5).toISOString() } : null,
  };
  const halo = value.tier === "halo";
  return (
    <section aria-labelledby="pv" className="rounded-[var(--radius-card)] bg-canvas p-4 sm:p-5">
      <h3 id="pv" className="flex items-center gap-2 font-bold"><Eye size={18} className="text-cobalt" /> {t("previewTitle")}</h3>
      <p className="mt-0.5 text-sm text-ink-soft">{t("previewHint")}</p>
      <div className={`pointer-events-none mt-4 ${halo ? "" : "max-w-[320px]"}`} aria-hidden>
        <Card item={{ ...card, promo }} locale={locale} labels={labels} />
      </div>
    </section>
  );
}

/** What each level gives, side by side, with its colour. */
function Compare({ tiers }: { tiers: PromoOffer["products"] }) {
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
