/** Car rentals: what the API sends, and small helpers shared by the booking panel, the rental section and the
 * owner's pages. Amounts are minor units of the listing's currency. */

export type DriverMode = "none" | "optional" | "required";
export type FuelPolicy = "full_to_full" | "same_to_same" | "prepaid";
export type Cancellation = "flexible" | "moderate" | "strict";
export type PayMethod = "card" | "cash";
export type CarRentalStatus = "requested" | "awaiting_payment" | "confirmed" | "active" | "returned" | "completed"
  | "declined" | "cancelled" | "expired" | "disputed";
export type CarRentalAction = "accept" | "decline" | "cancel" | "pickup" | "return" | "assign_driver" | "pay"
  | "confirm_pickup" | "confirm_return" | "dispute" | "review";

export interface RentalExtra { key: string; name: string; price: number; per: "day" | "trip" }
export type PointKind = "office" | "airport" | "station" | "port" | "hotel" | "other";
export interface RentalPoint {
  id: string; name: string; address: string | null; lat: number | null; lng: number | null; pickup: boolean; dropoff: boolean;
  /** What the point is (an airport, a station…), and its own fee for each end of the rental that uses it. */
  kind?: PointKind; fee?: number | null;
}

export interface CarRentalTerms {
  fleet_size: number; weekly_discount_pct: number; monthly_discount_pct: number; driver_mode: DriverMode;
  driver_price_day: number | null; delivery_fee: number | null; one_way_fee: number | null; min_days: number;
  max_days: number | null; min_driver_age: number; min_license_years: number; km_per_day: number | null;
  extra_km_fee: number | null; fuel_policy: FuelPolicy; deposit_amount: number | null; cancellation: Cancellation;
  instant_book: boolean; payment_methods: PayMethod[]; late_fee_hour: number | null; notice_hours: number;
  horizon_days: number; respond_hours: number; rules: string | null; extras: RentalExtra[];
}

export interface CarRentalCheck { km: number; fuel: number; note: string | null; at: string; renter_ok?: boolean; photos?: string[] }

export interface CarRental {
  id: string; code: string; status: CarRentalStatus; role: "renter" | "host" | "guest";
  listing: { id: string; code: string; title: string; cover: string | null };
  unit: number | null; start: string; end: string; days: number;
  pickup: { point_id: string | null; name: string | null; address: string | null; delivery: boolean };
  dropoff: { point_id: string | null; name: string | null; address: string | null; collection: boolean };
  with_driver: boolean; driver: { user_id: string; name: string | null } | null;
  quote: CarRentalQuote; currency: string; total: number; deposit: number;
  payment: { method: PayMethod; status: "unpaid" | "paid" | "refunded" | "partly_refunded"; test: boolean; pay_by: string | null; refund: number };
  fees: { late: number; extra_km: number; damage: number | null };
  payout: { amount: number; fee: number; status: "none" | "held" | "due" | "paid" | "cancelled" } | null;
  renter: { id: string; name: string; handle: string | null; driver_age: number | null; license_years: number | null };
  host: { id: string; name: string; handle: string | null };
  note: string | null; respond_by: string | null;
  pickup_check: CarRentalCheck | null; return_check: CarRentalCheck | null;
  dispute_until: string | null; dispute_note: string | null; closed_reason: string | null; cancelled_by: string | null;
  refund_if_cancelled: number | null; actions: CarRentalAction[]; created_at: string;
}

export interface CarRentalInfo {
  available: boolean; reason?: string; is_host?: boolean; terms?: CarRentalTerms; points?: RentalPoint[];
  price?: { amount: number | null; currency: string; period: string | null; daily: number | null };
  busy?: { start: string; end: string }[]; out_now?: number; rented_until?: string | null;
  payment?: { card: boolean; cash: boolean; card_test: boolean }; timezone?: string; mine?: CarRental | null;
}

export interface CarRentalQuote {
  available?: boolean; currency?: string; with_driver?: boolean; one_way_trip?: boolean; days: number; daily: number;
  base: number; discount: number; discount_pct: number; driver: number; delivery: number; one_way: number; points?: number;
  extras: { key: string; name: string; per: string; price: number; amount: number }[]; total: number; deposit: number;
  km_included: number | null; instant?: boolean; cancellation?: Cancellation;
}

export interface OwnerTerms extends CarRentalTerms {
  enabled: boolean; custom: boolean; points: RentalPoint[];
  /** Private calendar feed address for this car, when the host turned it on. */
  ical_token?: string | null;
  blocks: { id: string; unit: number | null; start: string; end: string; reason: string | null }[];
  price: { amount: number | null; currency: string; period: string | null };
}

export interface FleetView {
  start: string; end: string;
  cars: { listing: { id: string; public_code: string; title: string; status: string; enabled: boolean };
          fleet: number;
          rentals: { id: string; code: string; unit: number | null; status: CarRentalStatus; start: string; end: string; total: number; currency: string; renter: string }[];
          blocks: { id: string; unit: number | null; start: string; end: string; reason: string | null }[] }[];
  stats: { revenue: Record<string, number>; occupancy_pct: number; cars: number; requests: number; upcoming: number; out_now: number };
}

/** "2027-03-01T10:00" for a datetime-local input, in the visitor's own time. */
export function toLocalInput(d: Date): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}

/** The next whole hour at least `hours` from now. */
export function nextHour(hours: number, from = new Date()): Date {
  const d = new Date(from.getTime() + hours * 3_600_000);
  d.setMinutes(0, 0, 0);
  d.setHours(d.getHours() + 1);
  return d;
}

/** Started 24-hour periods between two times (the API counts the same way). */
export function rentalDays(start: Date, end: Date): number {
  const ms = end.getTime() - start.getTime();
  return ms > 0 ? Math.max(1, Math.ceil(ms / 86_400_000)) : 0;
}

/** Fuel in eighths of a tank → "6/8". */
export function fuelLabel(eighths: number): string {
  return eighths >= 8 ? "8/8" : `${Math.max(0, eighths)}/8`;
}

/** Statuses that still hold a car or wait on someone. */
export const OPEN_STATUSES: CarRentalStatus[] = ["requested", "awaiting_payment", "confirmed", "active", "returned", "disputed"];

export function statusTone(s: CarRentalStatus): string {
  if (s === "confirmed" || s === "active" || s === "completed") return "bg-trust-tint text-trust";
  if (s === "requested" || s === "awaiting_payment" || s === "returned") return "bg-signal-tint text-ink";
  if (s === "disputed") return "bg-danger/10 text-danger";
  return "bg-canvas text-ink-soft";
}

/** The pick-up and return a renter searched with, from a listing link the rental search made (?start=…&end=…). */
export function fromSearch(search: string, now = Date.now()): { start: Date; end: Date; driver: boolean } | null {
  const q = new URLSearchParams(search);
  const start = new Date(q.get("start") ?? "");
  const end = new Date(q.get("end") ?? "");
  if (Number.isNaN(start.getTime()) || Number.isNaN(end.getTime()) || end <= start || start.getTime() < now) return null;
  return { start, end, driver: q.get("driver") === "true" };
}

/** An instant as the value of a datetime-local box, read on the wall clock of `timeZone` (the place of the rental). */
export function toZoneInput(d: Date, timeZone: string): string {
  const f = new Intl.DateTimeFormat("en-CA", {
    timeZone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(d);
  const g = (t: string) => f.find((p) => p.type === t)?.value ?? "00";
  return `${g("year")}-${g("month")}-${g("day")}T${g("hour")}:${g("minute")}`;
}

/** A datetime-local value read on the wall clock of `timeZone`, back to the exact instant. */
export function fromZoneInput(v: string, timeZone: string): Date {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(v);
  if (!m) return new Date(NaN);
  const [y, mo, d, h, mi] = m.slice(1).map(Number) as [number, number, number, number, number];
  const guess = Date.UTC(y, mo - 1, d, h, mi);
  // The zone's offset at that moment: how far its wall clock sits from UTC (twice, to settle across a clock change).
  let t = guess;
  for (let i = 0; i < 2; i++) {
    const shown = toZoneInput(new Date(t), timeZone);
    const [sy, smo, sd, sh, smi] = shown.split(/[-T:]/).map(Number) as [number, number, number, number, number];
    t += guess - Date.UTC(sy, smo - 1, sd, sh, smi);
  }
  return new Date(t);
}
