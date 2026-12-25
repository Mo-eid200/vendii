/**
 * Stays: hotels, hostels, apartments and every place booked by the night. The search lives in the address (so it
 * can be shared, bookmarked and moved on the map); dates are the property's own calendar days (YYYY-MM-DD).
 */
import type { ListingCard } from "./types";

export const PROPERTY_TYPES = [
  "hotel", "apartment", "hostel", "guesthouse", "bnb", "aparthotel", "villa", "holiday_home", "resort", "motel", "room",
  "camping", "other",
] as const;
export type PropertyType = (typeof PROPERTY_TYPES)[number];
/** Places that carry stars. */
export const STARRED: readonly PropertyType[] = ["hotel", "aparthotel", "resort", "motel", "guesthouse", "bnb"];

export const ROOM_KINDS = ["room", "suite", "private_room", "dorm_bed", "studio", "apartment", "entire_place", "villa"] as const;
export type RoomKind = (typeof ROOM_KINDS)[number];
export const BED_TYPES = ["single", "double", "queen", "king", "twin", "sofa_bed", "bunk", "futon", "crib"] as const;
export type BedType = (typeof BED_TYPES)[number];

/** Every facility a place can list, the ones guests filter by most first. */
export const AMENITIES = [
  "wifi", "free_parking", "parking", "pool", "air_conditioning", "breakfast_available", "beachfront", "beach_access",
  "sea_view", "kitchen", "family_rooms", "pets_allowed", "airport_shuttle", "front_desk_24h", "restaurant", "bar",
  "gym", "spa", "sauna", "room_service", "elevator", "balcony", "terrace", "garden", "bbq", "mountain_view", "heating",
  "washer", "dryer", "laundry", "tv", "workspace", "non_smoking_rooms", "wheelchair_access", "ev_charging",
  "luggage_storage", "kids_club", "playground", "self_check_in", "security_24h",
] as const;
export type Amenity = (typeof AMENITIES)[number];
/** The facilities offered as search filters. */
export const FILTER_AMENITIES: readonly Amenity[] = [
  "wifi", "free_parking", "pool", "air_conditioning", "beachfront", "sea_view", "kitchen", "family_rooms",
  "pets_allowed", "airport_shuttle", "front_desk_24h", "spa", "gym", "wheelchair_access",
];
export const ROOM_AMENITIES = [
  "private_bathroom", "shared_bathroom", "air_conditioning", "heating", "wifi", "tv", "kitchen", "kitchenette", "minibar",
  "safe", "kettle", "coffee_machine", "desk", "balcony", "terrace", "sea_view", "city_view", "garden_view", "pool_view",
  "bathtub", "shower", "hairdryer", "washer", "soundproofing", "iron", "towels", "linens", "lockers", "private_entrance",
] as const;

export const STAY_FILTER_KEYS = [
  "location", "type", "stars", "price_max", "free_cancellation", "breakfast", "pay_at_property", "instant", "score_min",
  "amenities",
] as const;
export const STAY_OPTIONS = ["free_cancellation", "breakfast", "pay_at_property", "instant"] as const;
export const STAY_SORTS = ["recommended", "price_asc", "price_desc", "score", "stars"] as const;
export const SCORES = ["9", "8", "7", "6"] as const;
export const STAY_PAGE_SIZE = 20;
export const MAX_NIGHTS = 90;

export type Cancellation = "flexible" | "moderate" | "strict";
export type RatePlan = "standard" | "non_refundable";
export type StayStatus =
  | "requested" | "awaiting_payment" | "confirmed" | "checked_in" | "completed" | "declined" | "cancelled" | "expired"
  | "no_show";

export type Reviews = { count: number; score: number | null; scores: Record<string, number> } | null;

export type StayFacts = {
  type: PropertyType; stars: number | null; nights: number; total: number; per_night: number; currency: string;
  room: { id: string; name: string; kind: RoomKind }; rate_plan: RatePlan; free_until: string | null;
  breakfast_included: boolean; city_tax: number | null; rooms_left: number | null; instant: boolean;
  pay_at_property: boolean; amenities: string[]; reviews: Reviews;
};
export type StayItem = ListingCard & { stay: StayFacts };
export type StaySearch = { items: StayItem[]; total: number; has_more: boolean; nights: number; price_range: { min: number; max: number } | null };

export type Bed = { type: BedType; count: number };
export type Quote = {
  nights: number; rooms: number; adults: number; children: number; nightly: { date: string; price: number }[];
  room_total: number; extra_guests: number; children_fee: number; breakfast: number; breakfast_included: boolean;
  discount: number; discount_pct: number; discount_kind: "weekly" | "monthly" | null; nonref_discount: number;
  cleaning: number; total: number; city_tax: number; rate_plan: RatePlan; free_until: string | null; deposit: number | null;
};
export type Offer = { rate_plan: RatePlan; total: number; per_night: number; free_until: string | null; breakfast_included: boolean; city_tax: number | null; quote: Quote };
export type Room = {
  id: string; name: string; kind: RoomKind; inventory: number; max_adults: number; max_children: number;
  included_guests: number | null; size_m2: number | null; base_price: number; weekend_price: number | null;
  extra_guest_fee: number | null; child_fee: number | null; min_nights: number; max_nights: number | null;
  nonref_discount_pct: number | null; breakfast: "none" | "included" | "optional"; breakfast_price: number | null;
  description: string | null; active: boolean; sort_order: number; beds: Bed[]; amenities: string[];
  /** Private calendar feed address for this room type, when the host turned it on. */
  ical_token?: string | null;
};
export type GuestRoom = Room & {
  photos: string[];
  /** With dates: how many are free, each rate's price, or why it can't be booked. */
  available?: number; offers?: Offer[]; reason?: string | null; limit?: number | null;
  /** Without dates: the cheapest night in the next 90 days. */
  from_price?: number;
};
export type Policies = {
  property_type: PropertyType; stars: number | null; instant_book: boolean; payment_methods: ("card" | "cash")[];
  cancellation: Cancellation; weekly_discount_pct: number; monthly_discount_pct: number; cleaning_fee: number | null;
  city_tax: number | null; city_tax_basis: "person_night" | "room_night" | "stay"; deposit_amount: number | null;
  children_allowed: boolean; min_checkin_age: number; pets: "no" | "yes" | "on_request"; pet_fee: number | null;
  smoking: boolean; parties: boolean; amenities: string[]; languages: string[]; rules: string | null; notice_days: number;
  horizon_days: number; respond_hours: number; check_in_from: string | null; check_in_until: string | null;
  check_out_until: string | null; quiet_from: string | null; quiet_until: string | null;
};
export type PropertyPage = {
  listing_id: string; code: string; title: string; currency: string; timezone: string; policies: Policies;
  rooms: GuestRoom[]; reviews: Reviews; card: boolean;
  stay: { check_in: string; check_out: string; adults: number; children: number; rooms: number; nights: number } | null;
  full_nights: string[] | null;
};
export type QuoteOut = {
  quote: Quote; currency: string; available: number; enough: boolean; instant: boolean;
  payment_methods: ("card" | "cash")[]; cancellation: Cancellation;
};

export type Reservation = {
  id: string; code: string; status: StayStatus; role: "guest" | "host";
  listing: { id: string; code: string; title: string; cover: string | null; type: PropertyType };
  room: { id: string; name: string; kind: RoomKind }; rooms: number; check_in: string; check_out: string; nights: number;
  arrives_at: string; leaves_at: string; check_in_until: string | null; adults: number; children: number;
  rate_plan: RatePlan; breakfast: boolean; quote: Quote; currency: string; total: number; pay_at_property: number;
  payment: { method: "card" | "cash"; status: string; test: boolean; pay_by: string | null; refund: number };
  payout: { fee: number; net: number } | null;
  guest: { id: string; name: string; handle: string | null; arrival_time: string | null; requests: string | null };
  host: { id: string; name: string; handle: string | null };
  cancellation: Cancellation; respond_by: string | null; closed_reason: string | null; cancelled_by: string | null;
  refund_if_cancelled: number | null; actions: string[]; created_at: string;
};

export type Setup = {
  listing_id: string; currency: string; timezone: string;
  property: Omit<Policies, "check_in_from" | "check_out_until"> & { enabled: boolean; custom: boolean; check_in_from: string; check_out_until: string };
  rooms: Room[]; amenities: string[]; room_amenities: string[];
};
export type CalendarDay = { date: string; price: number; booked: number; blocked: number; free: number; min_nights: number; closed: boolean; closed_to_arrival: boolean; seasonal: boolean };
export type Calendar = {
  listing_id: string; currency: string; start: string; end: string;
  rooms: { room: Room; days: CalendarDay[] }[];
  blocks: { id: string; room_type_id: string; start: string; end: string; rooms: number; reason: string | null }[];
};

// --- dates ---------------------------------------------------------------------------------------------------------

/** Today's calendar day in a time zone, as YYYY-MM-DD. */
export function todayIn(timeZone = "UTC", now = new Date()): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  } catch {
    return now.toISOString().slice(0, 10);
  }
}

/** A calendar day moved by some days (no time zone: the day stays the day). */
export function addDays(day: string, n: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

/** Nights between two calendar days. */
export function nightsBetween(checkIn: string, checkOut: string): number {
  return Math.round((Date.parse(`${checkOut}T00:00:00Z`) - Date.parse(`${checkIn}T00:00:00Z`)) / 86_400_000);
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;
/** A day from the address, or null when it isn't one or has passed. */
export function readDay(v: string | undefined | null, today: string): string | null {
  if (!v || !DAY.test(v) || Number.isNaN(Date.parse(`${v}T00:00:00Z`))) return null;
  return v < today ? null : v;
}

/**
 * The stay a search runs for: the dates in the address when they make sense, otherwise tomorrow for two nights in the
 * country's own calendar. Guests and rooms are kept within what the booking allows.
 */
export function readStay(q: Record<string, string | undefined>, today: string) {
  let checkIn = readDay(q.check_in, today);
  let checkOut = readDay(q.check_out, today);
  if (!checkIn || !checkOut || checkOut <= checkIn || nightsBetween(checkIn, checkOut) > MAX_NIGHTS) {
    checkIn = addDays(today, 1);
    checkOut = addDays(today, 3);
  }
  const int = (v: string | undefined, lo: number, hi: number, d: number) => {
    const n = Number.parseInt(v ?? "", 10);
    return Number.isFinite(n) ? Math.min(hi, Math.max(lo, n)) : d;
  };
  const rooms = int(q.rooms, 1, 10, 1);
  const adults = Math.max(rooms, int(q.adults, 1, 30, 2));
  const children = int(q.children, 0, 10, 0);
  return { check_in: checkIn, check_out: checkOut, adults, children, rooms, nights: nightsBetween(checkIn, checkOut) };
}
export type StayAsk = ReturnType<typeof readStay>;

/** The part of the address that carries a stay into a property's page and its checkout. */
export function stayParams(s: Pick<StayAsk, "check_in" | "check_out" | "adults" | "children" | "rooms">): Record<string, string> {
  const out: Record<string, string> = { check_in: s.check_in, check_out: s.check_out, adults: String(s.adults) };
  if (s.children) out.children = String(s.children);
  if (s.rooms > 1) out.rooms = String(s.rooms);
  return out;
}

/** A calendar day for people: "Fri, 12 Mar". */
export function fmtDay(day: string, locale: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short" }): string {
  return new Intl.DateTimeFormat(locale === "ar" ? "ar-EG" : locale, { ...opts, timeZone: "UTC" }).format(new Date(`${day}T00:00:00Z`));
}

/** A moment (an ISO time) as the property's clock shows it: "Fri, 12 Mar, 14:00". */
export function fmtAt(iso: string, locale: string, timeZone: string, opts: Intl.DateTimeFormatOptions = { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }): string {
  try {
    return new Intl.DateTimeFormat(locale === "ar" ? "ar-EG" : locale, { ...opts, timeZone }).format(new Date(iso));
  } catch {
    return new Intl.DateTimeFormat(locale === "ar" ? "ar-EG" : locale, opts).format(new Date(iso));
  }
}

/** "14:00" in the reader's clock. */
export function fmtTime(hhmm: string | null, locale: string): string | null {
  if (!hhmm) return null;
  const [h, m] = hhmm.split(":").map(Number);
  return new Intl.DateTimeFormat(locale === "ar" ? "ar-EG" : locale, { hour: "numeric", minute: "2-digit", timeZone: "UTC" })
    .format(new Date(Date.UTC(2000, 0, 1, h ?? 0, m ?? 0)));
}

/** A guest score out of 10 in words, the way guests read it. */
export function scoreWord(score: number): "superb" | "very_good" | "good" | "pleasant" | "fair" {
  if (score >= 9) return "superb";
  if (score >= 8) return "very_good";
  if (score >= 7) return "good";
  if (score >= 6) return "pleasant";
  return "fair";
}

/** One value of a comma list in the address switched on or off. */
export function toggleIn(list: string | undefined, value: string): string {
  const set = new Set((list ?? "").split(",").filter(Boolean));
  if (set.has(value)) set.delete(value); else set.add(value);
  return [...set].join(",");
}

/** The colour a reservation's status shows in. */
export function statusTone(s: StayStatus): "trust" | "signal" | "danger" | "quiet" | "book" {
  if (s === "confirmed" || s === "checked_in") return "trust";
  if (s === "requested" || s === "awaiting_payment") return "signal";
  if (s === "completed") return "book";
  if (s === "no_show") return "danger";
  return "quiet";
}
