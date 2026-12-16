import { intlLocale, MINOR } from "./format";
import type { Money } from "./types";

/** Days a price cut stays flagged on cards (the API keeps the same window). */
export const DROP_DAYS = 30;

/** Price per m² in minor units, for property sold or let by the month. Nightly stays and other sectors: null. */
export function perSquareMeter(
  price: Pick<Money, "amount" | "currency">,
  attributes: Record<string, unknown>,
  categoryPath: string,
  tx: string,
): number | null {
  if (!categoryPath.startsWith("real_estate") || tx === "rent_short" || tx === "job") return null;
  if (!price.amount || price.amount <= 0 || !price.currency) return null;
  const area = num(attributes.area_m2) ?? num(attributes.land_area_m2);
  if (!area || area <= 0) return null;
  return Math.round(price.amount / area);
}

/** Whole-percent cut when the card's price came down in the last 30 days; null otherwise. */
export function recentDrop(drop: { from: number; at: string } | null | undefined, now: number, amount: number | null): number | null {
  if (!drop || !amount || drop.from <= amount) return null;
  const age = now - new Date(drop.at).getTime();
  if (!(age >= 0 && age <= DROP_DAYS * 86_400_000)) return null;
  const pct = Math.round((100 * (drop.from - amount)) / drop.from);
  return pct >= 1 ? pct : null;
}

/** Short price for a map pin: €85K, €1.2M, €650 (the full price is on the card). */
export function pinPrice(price: Pick<Money, "amount" | "currency">, locale: string): string | null {
  if (price.amount == null || !price.currency) return null;
  const major = price.amount / 10 ** (MINOR[price.currency] ?? 2);
  try {
    return new Intl.NumberFormat(intlLocale(locale), {
      style: "currency", currency: price.currency, notation: "compact", maximumFractionDigits: major >= 1_000_000 ? 1 : 0,
    }).format(major);
  } catch {
    return String(Math.round(major));
  }
}

/** Whole days between two instants (for "on VENDII for N days"). */
export function daysBetween(from: string, to: number): number {
  return Math.max(0, Math.floor((to - new Date(from).getTime()) / 86_400_000));
}

function num(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() && Number.isFinite(Number(v))) return Number(v);
  return null;
}
