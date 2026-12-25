/** One booking in the merchant's payments ledger: what the customer paid and what is the merchant's. */
export type PayoutStatus = "pending" | "held" | "due" | "paid" | "owed" | "settled" | "cancelled";

export interface Payout {
  id: string;
  source: "car_rental" | "stay";
  source_id: string;
  code: string;
  title: string;
  listing_id: string | null;
  method: "card" | "cash";
  currency: string;
  booked: number;
  refunded: number;
  gross: number;
  gateway_fee: number;
  platform_fee: number;
  net: number;
  platform_fee_pct: number;
  gateway_fee_bps: number;
  gateway_fee_fixed: number;
  test: boolean;
  status: PayoutStatus;
  due_on: string | null;
  paid_at: string | null;
  reference: string | null;
  starts_at: string | null;
  ends_at: string | null;
  created_at: string;
}

export interface PayoutSum { count: number; gross: number; gateway_fee: number; platform_fee: number; net: number; next_due: string | null }
export type PayoutTotals = { currency: string } & Partial<Record<PayoutStatus, PayoutSum>>;

export interface PayoutPage { items: Payout[]; has_more: boolean; totals: PayoutTotals[]; payout_business_days: number }

export const PAYOUT_FILTERS = ["all", "held", "due", "paid", "owed", "settled", "cancelled", "pending"] as const;

/** Where a booking's entry lives in the merchant's own screens. */
export function bookingHref(p: Pick<Payout, "source" | "source_id">): string {
  return p.source === "car_rental" ? `/account/car-rentals?tab=host&id=${p.source_id}` : `/account/rentals?id=${p.source_id}`;
}

/** The colour of each state: money on its way, money to act on, money settled, nothing. */
export function payoutTone(s: PayoutStatus): string {
  switch (s) {
    case "held": case "pending": return "bg-cobalt/10 text-cobalt";
    case "due": return "bg-book-tint text-book-strong";
    case "owed": return "bg-amber-100 text-amber-800";
    case "paid": case "settled": return "bg-emerald-100 text-emerald-800";
    default: return "bg-ink/5 text-ink-soft";
  }
}

/** A gateway fee as people read it: "2.9% + €0.30". */
export function gatewayRate(p: Pick<Payout, "gateway_fee_bps">): string {
  return `${(p.gateway_fee_bps / 100).toLocaleString("en", { maximumFractionDigits: 2 })}%`;
}
