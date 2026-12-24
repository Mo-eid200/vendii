/** The rental search lives in the address (so a search can be shared, bookmarked, and moved on the map). */

export const RENT_FILTER_KEYS = [
  "location", "category", "driver", "transmission", "fuel", "body", "seats", "price_max", "instant", "free_cancellation",
  "unlimited_km", "delivery", "one_way", "airport", "pay",
] as const;

export const RENT_TYPES = ["cars", "electric_vehicles", "motorcycles", "scooters", "commercial_vehicles"] as const;
export const RENT_TRANSMISSIONS = ["automatic", "manual"] as const;
export const RENT_FUELS = ["petrol", "diesel", "hybrid", "plugin_hybrid", "electric", "lpg"] as const;
export const RENT_BODIES = ["hatchback", "sedan", "suv", "wagon", "van", "coupe", "convertible", "pickup"] as const;
export const RENT_SEATS = ["2", "4", "5", "7", "9"] as const;
export const RENT_SORTS = ["recommended", "price_asc", "price_desc", "rating", "newest"] as const;
export const RENT_OPTIONS = ["instant", "free_cancellation", "airport", "unlimited_km", "delivery", "one_way"] as const;
export const PAGE_SIZE = 24;

/** Default times when the address has none: tomorrow at 10:00 for three days (Tirana time, where the cars are). */
export function defaultTimes(now = new Date()): { start: string; end: string } {
  const tirana = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Europe/Tirane", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", hourCycle: "h23",
  }).formatToParts(now);
  const get = (t: string) => Number(tirana.find((p) => p.type === t)?.value);
  const offsetH = get("hour") - now.getUTCHours();
  const off = ((offsetH + 36) % 24) - 12;            // Tirana's offset from UTC right now (+1 or +2)
  const start = new Date(Date.UTC(get("year"), get("month") - 1, get("day") + 1, 10 - off));
  return { start: start.toISOString(), end: new Date(start.getTime() + 3 * 86_400_000).toISOString() };
}

/** A time from the address, or null when it isn't one, or is in the past. */
export function readTime(v: string | undefined, now = Date.now()): string | null {
  if (!v) return null;
  const d = new Date(v);
  return Number.isNaN(d.getTime()) || d.getTime() < now - 3_600_000 ? null : d.toISOString();
}

/** One value of a comma list in the address switched on or off. */
export function toggleIn(list: string | undefined, value: string): string {
  const set = new Set((list ?? "").split(",").filter(Boolean));
  if (set.has(value)) set.delete(value); else set.add(value);
  return [...set].join(",");
}

/** A copy of the address query without some keys. */
export function omit(query: Record<string, string>, ...keys: string[]): Record<string, string> {
  return Object.fromEntries(Object.entries(query).filter(([k]) => !keys.includes(k)));
}
