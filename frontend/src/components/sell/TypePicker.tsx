"use client";

import { GoBadge } from "@/components/GoBadge";
import { Logo } from "@/components/Logo";
import {
  BedDouble, Bike, Briefcase, Building, Building2, BusFront, Car, Check, DoorOpen, Factory, Home, KeyRound, Landmark,
  Package, Sprout, Square, Store, Tractor, Truck, Wallet, Warehouse, Zap, type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";
import type { Category } from "@/lib/types";

export type Deal = "sale" | "installments" | "rent";
export type Period = "day" | "week" | "month" | "year";

export interface TypeChoice {
  sector: string | null;
  categoryId: string | null;
  /** A ready-made answer that comes with the type (e.g. land → agricultural). */
  preset: Record<string, unknown>;
  presetKey: string | null;
  deal: Deal | null;
  period: Period | null;
  /** VENDII Go (rented by the day: a car or a place to stay) or VENDII (sell, buy, rent by the month or year). */
  go?: boolean | null;
}

export const EMPTY_CHOICE: TypeChoice = { sector: null, categoryId: null, preset: {}, presetKey: null, deal: null, period: null, go: null };

/** Which side a choice is on; older drafts carry no flag, so it is read from the deal they hold. */
export function isGo(c: TypeChoice): boolean | null {
  if (c.go != null) return c.go;
  if (!c.sector) return null;
  return c.deal === "rent" && (c.period === "day" || c.period === "week");
}

/** The transaction type and price period a choice maps to (null until the choice is complete). */
export function resolveDeal(c: TypeChoice, category: Category | undefined, shortStaysOn: boolean):
  { tx: string; period: string; extra: Record<string, unknown> } | null {
  if (!category) return null;
  const has = (k: string) => category.transaction_types.includes(k);
  if (category.sector_key === "jobs") return has("job") ? { tx: "job", period: "month", extra: {} } : null;
  if (c.deal === "sale") return has("sale") ? { tx: "sale", period: "once", extra: {} } : null;
  if (c.deal === "installments") return has("sale") ? { tx: "sale", period: "once", extra: { payment_options: ["installments"] } } : null;
  if (c.deal === "rent" && c.period) {
    const short = c.period === "day" || c.period === "week";
    if (short) return shortOk(category, shortStaysOn) ? { tx: "rent_short", period: c.period, extra: {} } : null;
    return has("rent_long") ? { tx: "rent_long", period: c.period, extra: {} } : null;
  }
  return null;
}

function shortOk(category: Category, shortStaysOn: boolean): boolean {
  return category.transaction_types.includes("rent_short") && (category.sector_key !== "real_estate" || shortStaysOn);
}

const SECTORS: { key: string; icon: LucideIcon; tone: string }[] = [
  { key: "real_estate", icon: Building2, tone: "bg-brand-deep" },
  { key: "vehicles", icon: Car, tone: "bg-[#0f1626]" },
  { key: "jobs", icon: Briefcase, tone: "bg-[#12302b]" },
];

const ICONS: Record<string, LucideIcon> = {
  apartments: Building, studios: Square, condos: Building2, houses: Home, villas: Landmark, rooms: DoorOpen,
  offices: Briefcase, shops: Store, warehouses: Warehouse, land: Sprout,
  cars: Car, electric_cars: Zap, motorcycles: Bike, scooters: Bike, commercial_vehicles: Truck,
};

/** Land comes in two kinds people search for separately. */
const LAND_PRESETS = [
  { key: "agricultural", icon: Tractor, preset: { zoning: "agricultural" } },
  { key: "building", icon: Factory, preset: { zoning: "residential" } },
] as const;

/**
 * Step 1 of posting, one question at a time: what (homes, vehicles, jobs) → which type → which deal
 * (sale, installments or rent, and for rent: per day, week, month or year). Each answer opens the next.
 */
export function TypePicker({ categories, value, onChange, shortStaysOn }: {
  categories: Category[]; value: TypeChoice; onChange(v: TypeChoice): void; shortStaysOn: boolean;
}) {
  const t = useTranslations("sell");
  const go = isGo(value);
  const leaves = categories.filter((c) => c.is_leaf && c.sector_key === value.sector && (!go || shortOk(c, shortStaysOn)));
  const category = categories.find((c) => c.id === value.categoryId);
  const slug = (c: Category) => c.path.split(".").pop() ?? "";
  const groupOf = (c: Category) => c.path.split(".")[1] ?? "";

  // On VENDII Go the deal is always renting by the day, so picking the type completes the step.
  const pickType = (c: Category, preset: Record<string, unknown> = {}, presetKey: string | null = null) =>
    onChange({ ...value, go, categoryId: c.id, preset, presetKey, deal: go ? "rent" : null, period: go ? "day" : null });

  const tile = (key: string, label: string, Icon: LucideIcon, on: boolean, onClick: () => void) => (
    <button key={key} type="button" onClick={onClick} aria-pressed={on}
            className={`group relative flex min-h-[92px] flex-col items-start justify-between gap-2 rounded-[var(--radius-card)] border p-4 text-start transition ${on ? "border-cobalt bg-cobalt-tint/50 ring-2 ring-cobalt/25" : "border-line-strong bg-surface hover:-translate-y-0.5 hover:border-cobalt/50 hover:shadow-[var(--shadow-card)]"}`}>
      <span className={`flex h-10 w-10 items-center justify-center rounded-xl ${on ? "bg-cobalt text-on-cobalt" : "bg-canvas text-cobalt"}`}><Icon size={20} /></span>
      <span className="text-[15px] font-semibold leading-tight">{label}</span>
      {on && <Check size={16} className="absolute end-3 top-3 text-cobalt" />}
    </button>
  );

  const groups: { key: string; items: Category[] }[] = [];
  for (const c of leaves) {
    const g = value.sector === "real_estate" ? groupOf(c) : "all";
    const found = groups.find((x) => x.key === g);
    if (found) found.items.push(c); else groups.push({ key: g, items: [c] });
  }

  const deals: { key: Deal; icon: LucideIcon }[] = category && category.sector_key !== "jobs" ? [
    ...(category.transaction_types.includes("sale") ? [{ key: "sale" as Deal, icon: KeyRound }] : []),
    ...((category.sector_key === "real_estate" || category.sector_key === "vehicles") && category.transaction_types.includes("sale")
      ? [{ key: "installments" as Deal, icon: Wallet }] : []),
    ...(category.transaction_types.includes("rent_long") ? [{ key: "rent" as Deal, icon: Package }] : []),
  ] : [];
  // By the day and by the week belong to VENDII Go; VENDII rents by the month or the year.
  const periods: Period[] = category ? [
    ...(go && shortOk(category, shortStaysOn) ? ["day", "week"] as Period[] : []),
    ...(!go && category.transaction_types.includes("rent_long") ? ["month", "year"] as Period[] : []),
  ] : [];

  return (
    <div className="space-y-8">
      <section>
        <h2 className="text-xl font-bold">{t("pick.brand.title")}</h2>
        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          {([false, true] as const).map((g) => {
            const on = go === g;
            return (
              <button key={String(g)} type="button" aria-pressed={on} onClick={() => onChange({ ...EMPTY_CHOICE, go: g })}
                      className={`relative flex flex-col items-start gap-3 rounded-[var(--radius-card)] border p-5 text-start transition ${on
                        ? g ? "border-book bg-book-tint ring-4 ring-book/25" : "border-cobalt bg-cobalt-tint/60 ring-4 ring-cobalt/25"
                        : "border-line-strong bg-surface hover:-translate-y-0.5 hover:shadow-[var(--shadow-card)]"}`}>
                <span className="flex items-center gap-2"><Logo className="h-7" />{g && <GoBadge size="lg" />}</span>
                <span className="font-semibold">{t(g ? "pick.brand.go" : "pick.brand.vendii")}</span>
                <span className="text-sm text-ink-soft">{t(g ? "pick.brand.goSub" : "pick.brand.vendiiSub")}</span>
                {on && <Check size={18} className={`absolute end-4 top-4 ${g ? "text-book" : "text-cobalt"}`} />}
              </button>
            );
          })}
        </div>
      </section>

      {go != null && (
      <section className="animate-rise">
        <h2 className="text-xl font-bold">{t(go ? "pick.goWhat" : "pick.what")}</h2>
        <div className={`mt-4 grid gap-3 ${go ? "sm:grid-cols-2" : "sm:grid-cols-3"}`}>
          {SECTORS.filter((x) => !go || x.key !== "jobs").map(({ key, icon: SectorIcon, tone }) => {
            const on = value.sector === key;
            const Icon = go && key === "real_estate" ? BedDouble : SectorIcon;
            return (
              <button key={key} type="button" aria-pressed={on}
                      onClick={() => onChange({ ...EMPTY_CHOICE, go, sector: key })}
                      className={`relative flex flex-col items-start gap-3 overflow-hidden rounded-[var(--radius-card)] p-5 text-start text-white transition ${tone} ${on ? "ring-4 ring-cobalt/40" : "opacity-90 hover:-translate-y-0.5 hover:opacity-100"}`}>
                <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-white/15"><Icon size={22} /></span>
                <span className="display text-xl font-bold">{t(go ? `pick.goSectors.${key}` : `pick.sectors.${key}`)}</span>
                <span className="text-sm text-white/75">{t(go ? `pick.goSectorsSub.${key}` : `pick.sectorsSub.${key}`)}</span>
                {on && <Check size={18} className="absolute end-4 top-4" />}
              </button>
            );
          })}
        </div>
      </section>
      )}

      {value.sector && (
        <section className="animate-rise">
          <h2 className="text-xl font-bold">{value.sector === "jobs" ? t("pick.field") : t("pick.type")}</h2>
          {groups.map((g) => (
            <div key={g.key} className="mt-4">
              {value.sector === "real_estate" && <p className="mb-2 text-sm font-semibold text-ink-soft">{t(`pick.groups.${g.key}`)}</p>}
              <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-4">
                {g.items.flatMap((c) => slug(c) === "land"
                  ? LAND_PRESETS.map((p) => tile(`${c.id}-${p.key}`, t(`pick.land.${p.key}`), p.icon,
                      value.categoryId === c.id && value.presetKey === p.key, () => pickType(c, { ...p.preset }, p.key)))
                  : [tile(c.id, c.name, ICONS[slug(c)] ?? (value.sector === "jobs" ? Briefcase : value.sector === "vehicles" ? BusFront : Building),
                      value.categoryId === c.id, () => pickType(c))])}
              </div>
            </div>
          ))}
        </section>
      )}

      {category && !go && deals.length > 0 && (
        <section className="animate-rise">
          <h2 className="text-xl font-bold">{t("pick.deal")}</h2>
          <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-3">
            {deals.map(({ key, icon }) => tile(key, t(`pick.deals.${key}`), icon, value.deal === key,
              () => onChange({ ...value, deal: key, period: key === "rent" ? (periods.length === 1 ? periods[0]! : null) : null })))}
          </div>
          {value.deal === "installments" && <p className="mt-2 text-sm text-ink-soft">{t("pick.installmentsHint")}</p>}
        </section>
      )}

      {category && !go && value.deal === "rent" && (
        <section className="animate-rise">
          <h2 className="text-xl font-bold">{t("pick.period")}</h2>
          <div className="mt-4 flex flex-wrap gap-2" role="radiogroup" aria-label={t("pick.period")}>
            {periods.map((p) => (
              <button key={p} type="button" role="radio" aria-checked={value.period === p}
                      onClick={() => onChange({ ...value, period: p })}
                      className={`chip h-12 px-6 text-[15px] ${value.period === p ? "chip-on" : ""}`}>{t(`rentPeriods.${p}`)}</button>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
