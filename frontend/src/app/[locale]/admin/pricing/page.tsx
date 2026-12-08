"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgePercent, History, Loader2, Megaphone, Monitor, RotateCcw, Save, Smartphone, Sparkles, Tag, Zap } from "lucide-react";
import { useFormatter, useLocale, useTranslations } from "next-intl";
import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useToast } from "@/components/admin/ui";
import { api, ApiError } from "@/lib/api";
import { formatMoney } from "@/lib/format";

/* ------------------------------------------------------------------------------------------------ */
/* Types (GET /v1/admin/pricing)                                                                    */
/* ------------------------------------------------------------------------------------------------ */
interface Discount { pct: number; until: string | null; running: boolean }
interface PromoItem { key: string; name: string; tone: string; level: number | null; is_active: boolean; channels: string[]; prices: Record<string, number | null> }
interface Snapshot {
  currency: string;
  discounts: { promotions: Discount; marketing: Discount; allow_stacking: boolean };
  promotions: { durations: { key: string; hours: number; label: string }[]; groups: { kind: "tier" | "flash" | "ribbon" | "social"; items: PromoItem[] }[] };
  banners: { placement_key: string; name: string; sizes: { desktop: { w: number; h: number }; mobile: { w: number; h: number } };
             plans: { key: string; days: number; price: number; is_active: boolean }[] }[];
  design: { key: string; price: number; is_active: boolean } | null;
  social_packages: { key: string; name: string; is_active: boolean; channels: string[]; prices: { days: number; price: number; is_active: boolean }[] }[];
  history: { at: string; who: string | null; changes: { what: string; from?: unknown; to: unknown }[] }[];
}

type DiscountDraft = { on: boolean; pct: string; until: string };
interface Draft {
  promo: Record<string, string>;          // "product|duration" → euros typed by the owner
  productOn: Record<string, boolean>;
  plan: Record<string, string>;           // plan key → euros
  planOn: Record<string, boolean>;
  design: string;
  svc: Record<string, string>;            // "service|days" → euros
  svcOn: Record<string, boolean>;
  disc: { promotions: DiscountDraft; marketing: DiscountDraft };
  stacking: boolean;
}

const TONE_DOT: Record<string, string> = {
  blue: "#2f6feb", orange: "#f08c00", red: "#e03131", halo: "conic-gradient(#7b5cff,#2f6feb,#19c2b0,#f5c518,#ff5c8a,#7b5cff)",
  rose: "#e64980", signal: "#f5c518", teal: "#12b886", violet: "#7b5cff", ink: "#495057",
};

const toEuros = (cents: number | null | undefined) => (cents == null ? "" : (cents / 100).toFixed(2).replace(/\.00$/, ""));
/** "3.5", "3,50", "3" → cents; null when it isn't a price. */
function toCents(v: string): number | null {
  const t = v.trim().replace(",", ".");
  if (!t || !/^\d{1,6}(\.\d{1,2})?$/.test(t)) return null;
  return Math.round(Number(t) * 100);
}
const dateOnly = (iso: string | null) => (iso ? iso.slice(0, 10) : "");

function fromSnapshot(s: Snapshot): Draft {
  const promo: Record<string, string> = {};
  const productOn: Record<string, boolean> = {};
  for (const g of s.promotions.groups) for (const it of g.items) {
    productOn[it.key] = it.is_active;
    for (const [d, a] of Object.entries(it.prices)) promo[`${it.key}|${d}`] = toEuros(a);
  }
  const plan: Record<string, string> = {}, planOn: Record<string, boolean> = {};
  for (const b of s.banners) for (const p of b.plans) { plan[p.key] = toEuros(p.price); planOn[p.key] = p.is_active; }
  const svc: Record<string, string> = {}, svcOn: Record<string, boolean> = {};
  for (const sp of s.social_packages) for (const p of sp.prices) { svc[`${sp.key}|${p.days}`] = toEuros(p.price); svcOn[`${sp.key}|${p.days}`] = p.is_active; }
  const d = (x: Discount): DiscountDraft => ({ on: x.pct > 0, pct: String(x.pct || 50), until: dateOnly(x.until) });
  return { promo, productOn, plan, planOn, design: toEuros(s.design?.price), svc, svcOn,
           disc: { promotions: d(s.discounts.promotions), marketing: d(s.discounts.marketing) }, stacking: s.discounts.allow_stacking };
}

/* ------------------------------------------------------------------------------------------------ */

export default function PricingPage() {
  const t = useTranslations("admin.pricing");
  const locale = useLocale();
  const f = useFormatter();
  const qc = useQueryClient();
  const toast = useToast();
  const q = useQuery({ queryKey: ["admin-pricing"], queryFn: () => api<Snapshot>("/v1/admin/pricing") });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [base, setBase] = useState<Draft | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (q.data && !base) { const d = fromSnapshot(q.data); setDraft(d); setBase(d); }
  }, [q.data, base]);

  const money = (cents: number) => formatMoney({ amount: cents, currency: q.data?.currency ?? "EUR" }, locale) ?? "";
  const pctOf = (area: "promotions" | "marketing") => {
    const d = draft?.disc[area];
    if (!d?.on) return 0;
    const n = Number(d.pct);
    const ended = d.until && new Date(`${d.until}T23:59:59`) < new Date();
    return Number.isFinite(n) && n > 0 && n <= 90 && !ended ? n : 0;
  };

  /** Everything the owner changed, as the API expects it; invalid cells stop the save. */
  const diff = useMemo(() => {
    if (!draft || !base || !q.data) return null;
    const invalid: string[] = [];
    const body: Record<string, unknown> = {};
    const promo = Object.keys(draft.promo).filter((k) => draft.promo[k] !== base.promo[k]).map((k) => {
      const [product_key, duration_key] = k.split("|"); const amount = toCents(draft.promo[k]!);
      if (amount == null) invalid.push(k);
      return { product_key, duration_key, amount };
    });
    if (promo.length) body.promotion_prices = promo;
    const products = Object.keys(draft.productOn).filter((k) => draft.productOn[k] !== base.productOn[k]).map((key) => ({ key, is_active: draft.productOn[key] }));
    if (products.length) body.products = products;
    const plans = Object.keys(draft.plan).filter((k) => draft.plan[k] !== base.plan[k] || draft.planOn[k] !== base.planOn[k]).map((key) => {
      const price = toCents(draft.plan[key]!); if (price == null) invalid.push(key);
      return { key, price, is_active: draft.planOn[key] };
    });
    if (plans.length) body.banner_plans = plans;
    if (draft.design !== base.design) { const c = toCents(draft.design); if (c == null) invalid.push("design"); body.design_price = c; }
    const svc = Object.keys(draft.svc).filter((k) => draft.svc[k] !== base.svc[k] || draft.svcOn[k] !== base.svcOn[k]).map((k) => {
      const [service_key, days] = k.split("|"); const price = toCents(draft.svc[k]!); if (price == null) invalid.push(k);
      return { service_key, days: Number(days), price, is_active: draft.svcOn[k] };
    });
    if (svc.length) body.service_prices = svc;
    const discounts: Record<string, unknown> = {};
    for (const area of ["promotions", "marketing"] as const) {
      const a = draft.disc[area], b = base.disc[area];
      if (a.on !== b.on || a.pct !== b.pct || a.until !== b.until) {
        const pct = a.on ? Number(a.pct) : 0;
        if (a.on && !(pct >= 1 && pct <= 90)) invalid.push(`${area}.pct`);
        discounts[area] = { pct, until: a.until ? new Date(`${a.until}T23:59:59`).toISOString() : null };
      }
    }
    if (draft.stacking !== base.stacking) discounts.allow_stacking = draft.stacking;
    if (Object.keys(discounts).length) body.discounts = discounts;
    const count = promo.length + products.length + plans.length + svc.length + (body.design_price !== undefined ? 1 : 0)
      + Object.keys(discounts).length;
    return { body, count, invalid };
  }, [draft, base, q.data]);

  async function save() {
    if (!diff || diff.invalid.length) return;
    setSaving(true);
    try {
      const out = await api<Snapshot & { saved: number }>("/v1/admin/pricing", { method: "PUT", body: diff.body });
      qc.setQueryData(["admin-pricing"], out);
      const d = fromSnapshot(out); setDraft(d); setBase(d);
      toast(t("saved", { n: out.saved }));
    } catch (e) {
      toast(e instanceof ApiError ? e.problem.title : String(e), "error");
    } finally {
      setSaving(false);
    }
  }

  if (q.isError) return <p className="panel p-8 text-center text-ink-soft">{t("noAccess")}</p>;
  if (!q.data || !draft || !base) return <div className="space-y-4"><div className="skeleton h-40" /><div className="skeleton h-96" /></div>;
  const s = q.data;
  const set = (fn: (d: Draft) => Draft) => setDraft((d) => (d ? fn(structuredClone(d)) : d));
  const promoPct = pctOf("promotions"), mkPct = pctOf("marketing");
  const groupIcon: Record<string, ReactNode> = { tier: <Sparkles size={16} />, flash: <Zap size={16} />, ribbon: <Tag size={16} />, social: <Megaphone size={16} /> };

  return (
    <div className="space-y-8 pb-28">
      <header>
        <h1 className="text-[28px] font-bold">{t("title")}</h1>
        <p className="mt-1 max-w-3xl text-ink-soft">{t("subtitle")}</p>
      </header>

      {/* Discounts */}
      <section className="grid gap-4 lg:grid-cols-2">
        {(["promotions", "marketing"] as const).map((area) => (
          <DiscountCard key={area} title={t(`discount.${area}`)} hint={t(`discount.${area}Hint`)} value={draft.disc[area]} live={s.discounts[area]}
                        example={area === "promotions" ? 1000 : 4500} money={money}
                        onChange={(v) => set((d) => { d.disc[area] = v; return d; })} />
        ))}
        <label className="panel flex items-start gap-3 p-4 lg:col-span-2">
          <Switch on={draft.stacking} onChange={(v) => set((d) => { d.stacking = v; return d; })} label={t("stacking")} />
          <span><b className="block">{t("stacking")}</b><span className="text-sm text-ink-soft">{t("stackingHint")}</span></span>
        </label>
      </section>

      {/* Listing promotions */}
      <section className="space-y-4">
        <SectionHead icon={<BadgePercent size={20} />} title={t("promotionsTitle")} hint={t("promotionsHint")} pct={promoPct} />
        {s.promotions.groups.map((g) => {
          const cols = s.promotions.durations.filter((d) => g.items.some((it) => d.key in it.prices));
          return (
            <div key={g.kind} className="panel overflow-x-auto">
              <table className="w-full min-w-[720px] text-sm">
                <thead>
                  <tr className="border-b border-line text-start">
                    <th className="px-4 py-3 text-start"><span className="inline-flex items-center gap-2 font-bold">{groupIcon[g.kind]} {t(`group.${g.kind}`)}</span></th>
                    {cols.map((d) => <th key={d.key} className="px-2 py-3 text-center font-semibold text-ink-soft">{d.label}</th>)}
                  </tr>
                </thead>
                <tbody>
                  {g.items.map((it) => (
                    <tr key={it.key} className={`border-b border-line last:border-0 ${draft.productOn[it.key] ? "" : "opacity-50"}`}>
                      <td className="px-4 py-2.5">
                        <div className="flex items-center gap-3">
                          <Switch on={draft.productOn[it.key]!} label={it.name} onChange={(v) => set((d) => { d.productOn[it.key] = v; return d; })} />
                          <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ background: TONE_DOT[it.tone] ?? "#8a94a6" }} aria-hidden />
                          <span className="font-semibold">{it.name}</span>
                        </div>
                      </td>
                      {cols.map((d) => {
                        const k = `${it.key}|${d.key}`;
                        return (
                          <td key={d.key} className="px-1.5 py-2 align-top">
                            {k in draft.promo
                              ? <PriceCell value={draft.promo[k]!} changed={draft.promo[k] !== base.promo[k]} pct={promoPct} money={money}
                                           onChange={(v) => set((x) => { x.promo[k] = v; return x; })} />
                              : <span className="block text-center text-ink-faint">—</span>}
                          </td>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          );
        })}
      </section>

      {/* Banners */}
      <section className="space-y-4">
        <SectionHead icon={<Monitor size={20} />} title={t("bannersTitle")} hint={t("bannersHint")} pct={mkPct} />
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr className="border-b border-line">
                <th className="px-4 py-3 text-start font-bold">{t("slot")}</th>
                {[7, 14, 30].map((d) => <th key={d} className="px-2 py-3 text-center font-semibold text-ink-soft">{t("days", { n: d })}</th>)}
              </tr>
            </thead>
            <tbody>
              {s.banners.map((b) => (
                <tr key={b.placement_key} className="border-b border-line last:border-0">
                  <td className="px-4 py-2.5">
                    <p className="font-semibold">{b.name}</p>
                    <p className="mt-0.5 flex flex-wrap gap-x-3 text-xs text-ink-faint" dir="ltr">
                      <span className="inline-flex items-center gap-1"><Monitor size={12} /> {b.sizes.desktop.w}×{b.sizes.desktop.h}</span>
                      <span className="inline-flex items-center gap-1"><Smartphone size={12} /> {b.sizes.mobile.w}×{b.sizes.mobile.h}</span>
                    </p>
                  </td>
                  {[7, 14, 30].map((days) => {
                    const p = b.plans.find((x) => x.days === days);
                    if (!p) return <td key={days} className="text-center text-ink-faint">—</td>;
                    return (
                      <td key={days} className={`px-1.5 py-2 align-top ${draft.planOn[p.key] ? "" : "opacity-50"}`}>
                        <PriceCell value={draft.plan[p.key]!} changed={draft.plan[p.key] !== base.plan[p.key]} pct={mkPct} money={money}
                                   onChange={(v) => set((x) => { x.plan[p.key] = v; return x; })}
                                   on={draft.planOn[p.key]} onToggle={(v) => set((x) => { x.planOn[p.key] = v; return x; })} />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Business packages */}
      <section className="space-y-4">
        <SectionHead icon={<Megaphone size={20} />} title={t("packagesTitle")} hint={t("packagesHint")} pct={mkPct} />
        <div className="panel overflow-x-auto">
          <table className="w-full min-w-[720px] text-sm">
            <thead>
              <tr className="border-b border-line">
                <th className="px-4 py-3 text-start font-bold">{t("package")}</th>
                {[7, 14, 30].map((d) => <th key={d} className="px-2 py-3 text-center font-semibold text-ink-soft">{t("days", { n: d })}</th>)}
              </tr>
            </thead>
            <tbody>
              {s.design && (
                <tr className="border-b border-line">
                  <td className="px-4 py-2.5"><p className="font-semibold">{t("design")}</p><p className="text-xs text-ink-faint">{t("designHint")}</p></td>
                  <td colSpan={3} className="px-1.5 py-2">
                    <div className="max-w-[180px]">
                      <PriceCell value={draft.design} changed={draft.design !== base.design} pct={mkPct} money={money}
                                 onChange={(v) => set((x) => { x.design = v; return x; })} />
                    </div>
                  </td>
                </tr>
              )}
              {s.social_packages.map((sp) => (
                <tr key={sp.key} className="border-b border-line last:border-0">
                  <td className="px-4 py-2.5 font-semibold">{sp.name}</td>
                  {[7, 14, 30].map((days) => {
                    const k = `${sp.key}|${days}`;
                    if (!(k in draft.svc)) return <td key={days} className="text-center text-ink-faint">—</td>;
                    return (
                      <td key={days} className={`px-1.5 py-2 align-top ${draft.svcOn[k] ? "" : "opacity-50"}`}>
                        <PriceCell value={draft.svc[k]!} changed={draft.svc[k] !== base.svc[k]} pct={mkPct} money={money}
                                   onChange={(v) => set((x) => { x.svc[k] = v; return x; })}
                                   on={draft.svcOn[k]} onToggle={(v) => set((x) => { x.svcOn[k] = v; return x; })} />
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* History */}
      <section className="panel p-5">
        <h2 className="flex items-center gap-2 text-lg font-bold"><History size={18} /> {t("history")}</h2>
        {s.history.length === 0 ? <p className="mt-2 text-sm text-ink-soft">{t("noHistory")}</p> : (
          <ul className="mt-3 divide-y divide-line">
            {s.history.map((h, i) => (
              <li key={i} className="py-2.5 text-sm">
                <p className="text-ink-soft">{f.dateTime(new Date(h.at), { dateStyle: "medium", timeStyle: "short" })} · <b className="text-ink">{h.who ?? "—"}</b></p>
                <p className="mt-0.5 text-xs text-ink-faint" dir="ltr">
                  {h.changes.slice(0, 8).map((c) => `${c.what}: ${fmt(c.what, c.from)} → ${fmt(c.what, c.to)}`).join(" · ")}{h.changes.length > 8 ? ` · +${h.changes.length - 8}` : ""}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      {/* Save bar */}
      {diff && diff.count > 0 && (
        <div className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-surface/95 backdrop-blur">
          <div className="mx-auto flex max-w-5xl flex-wrap items-center gap-3 px-4 py-3">
            <p className="me-auto text-sm">
              <b>{t("changes", { n: diff.count })}</b>
              {diff.invalid.length > 0 && <span className="ms-2 text-danger">{t("invalid", { n: diff.invalid.length })}</span>}
            </p>
            <button type="button" className="btn-ghost" onClick={() => setDraft(structuredClone(base))}><RotateCcw size={16} /> {t("discard")}</button>
            <button type="button" className="btn-primary" disabled={saving || diff.invalid.length > 0} onClick={() => void save()}>
              {saving ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />} {t("save")}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

/** History values: prices are stored in cents, everything else is shown as it is. */
function fmt(what: string, v: unknown): string {
  if (v == null) return "—";
  if (typeof v === "number" && !/%|active|stacking/.test(what)) return `${(v / 100).toFixed(2)} €`;
  if (/until/.test(what)) return String(v).slice(0, 10);
  return String(v);
}

/* ------------------------------------------------------------------------------------------------ */
/* Parts                                                                                            */
/* ------------------------------------------------------------------------------------------------ */

function SectionHead({ icon, title, hint, pct }: { icon: ReactNode; title: string; hint: string; pct: number }) {
  const t = useTranslations("admin.pricing");
  return (
    <div className="flex flex-wrap items-end gap-3">
      <div className="me-auto">
        <h2 className="flex items-center gap-2 text-xl font-bold">{icon} {title}</h2>
        <p className="mt-0.5 text-sm text-ink-soft">{hint}</p>
      </div>
      <span className={`badge h-7 px-3 text-xs ${pct ? "bg-trust-tint text-trust" : "bg-canvas text-ink-soft"}`}>
        {pct ? t("customersPay", { pct }) : t("noDiscount")}
      </span>
    </div>
  );
}

/** One price: the real price typed in euros, and right under it what the customer pays today. */
function PriceCell({ value, onChange, changed, pct, money, on, onToggle }: {
  value: string; onChange(v: string): void; changed: boolean; pct: number; money(c: number): string;
  on?: boolean; onToggle?(v: boolean): void;
}) {
  const t = useTranslations("admin.pricing");
  const cents = toCents(value);
  const bad = cents == null;
  return (
    <div className="mx-auto w-full min-w-[92px] max-w-[140px]">
      <div className={`flex items-center rounded-[var(--radius-control)] border bg-surface pe-2 transition ${bad ? "border-danger ring-2 ring-danger/20" : changed ? "border-cobalt ring-2 ring-cobalt/20" : "border-line-strong"}`}>
        <input value={value} onChange={(e) => onChange(e.target.value)} inputMode="decimal" dir="ltr"
               className="h-9 w-full min-w-0 bg-transparent ps-2.5 text-end font-semibold tabular outline-none" aria-invalid={bad} />
        <span className="ps-1 text-xs text-ink-faint">€</span>
      </div>
      <p className="mt-1 h-4 text-center text-[11px] tabular">
        {cents != null && pct > 0 ? <span className="font-semibold text-trust">→ {money(Math.round(cents * (100 - pct) / 100))}</span> : null}
      </p>
      {onToggle && (
        <button type="button" onClick={() => onToggle(!on)} aria-pressed={on}
                className={`mx-auto mt-0.5 block rounded-full px-2 text-[11px] font-semibold ${on ? "text-ink-faint hover:text-danger" : "bg-danger-tint text-danger"}`}>
          {on ? t("onSale") : t("offSale")}
        </button>
      )}
    </div>
  );
}

function Switch({ on, onChange, label }: { on: boolean; onChange(v: boolean): void; label: string }) {
  return (
    <button type="button" role="switch" aria-checked={on} aria-label={label} onClick={(e) => { e.preventDefault(); onChange(!on); }}
            className={`relative h-6 w-10 shrink-0 rounded-full transition-colors ${on ? "bg-cobalt" : "bg-line-strong"}`}>
      <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${on ? "start-[18px]" : "start-0.5"}`} />
    </button>
  );
}

function DiscountCard({ title, hint, value, live, example, money, onChange }: {
  title: string; hint: string; value: DiscountDraft; live: Discount; example: number; money(c: number): string; onChange(v: DiscountDraft): void;
}) {
  const t = useTranslations("admin.pricing");
  const f = useFormatter();
  const pct = Number(value.pct);
  const validPct = Number.isFinite(pct) && pct >= 1 && pct <= 90;
  const ended = value.until && new Date(`${value.until}T23:59:59`) < new Date();
  const status = !value.on ? t("statusOff") : ended ? t("statusEnded") : value.until
    ? t("statusUntil", { date: f.dateTime(new Date(`${value.until}T12:00:00`), { dateStyle: "medium" }) }) : t("statusOpen");
  return (
    <div className={`panel relative overflow-hidden p-5 ${value.on && !ended ? "ring-2 ring-trust/40" : ""}`}>
      {value.on && !ended && <div aria-hidden className="pointer-events-none absolute -end-10 -top-10 h-32 w-32 rounded-full bg-trust/10" />}
      <div className="relative flex items-start gap-3">
        <Switch on={value.on} label={title} onChange={(on) => onChange({ ...value, on })} />
        <div className="min-w-0 flex-1">
          <h3 className="font-bold">{title}</h3>
          <p className="text-sm text-ink-soft">{hint}</p>
        </div>
        <span className={`badge h-6 shrink-0 px-2.5 text-xs ${value.on && !ended ? "bg-trust-tint text-trust" : "bg-canvas text-ink-soft"}`}>{status}</span>
      </div>
      <div className={`relative mt-4 grid gap-4 sm:grid-cols-2 ${value.on ? "" : "pointer-events-none opacity-40"}`}>
        <div>
          <label className="label">{t("percent")}</label>
          <div className="flex items-center gap-2">
            <div className={`flex w-24 items-center rounded-[var(--radius-control)] border pe-2 ${validPct ? "border-line-strong" : "border-danger"}`}>
              <input className="h-10 w-full bg-transparent ps-3 text-end text-lg font-bold tabular outline-none" inputMode="numeric" dir="ltr"
                     value={value.pct} onChange={(e) => onChange({ ...value, pct: e.target.value.replace(/\D/g, "").slice(0, 2) })} />
              <span className="ps-1 font-bold text-ink-soft">%</span>
            </div>
            {[10, 25, 50].map((p) => (
              <button key={p} type="button" onClick={() => onChange({ ...value, pct: String(p) })}
                      className={`chip h-9 px-3 ${value.pct === String(p) ? "chip-on" : ""}`}>{p}%</button>
            ))}
          </div>
        </div>
        <div>
          <label className="label">{t("until")}</label>
          <input type="date" className="field h-10" value={value.until} onChange={(e) => onChange({ ...value, until: e.target.value })} />
          <p className="mt-1 text-xs text-ink-faint">{t("untilHint")}</p>
        </div>
      </div>
      <p className="relative mt-4 rounded-lg bg-canvas px-3 py-2 text-sm">
        {t("example")}: <s className="text-ink-faint">{money(example)}</s>{" "}
        <b className="text-trust">{money(value.on && validPct && !ended ? Math.round(example * (100 - pct) / 100) : example)}</b>
        {live.running && <span className="ms-2 text-xs text-ink-faint">· {t("liveNow", { pct: live.pct })}</span>}
      </p>
    </div>
  );
}
