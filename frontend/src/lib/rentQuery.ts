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

/** Default times when the address has none: tomorrow at 10:00 for three days, in the country's own time zone. */
export function defaultTimes(now = new Date(), timeZone = "UTC"): { start: string; end: string } {
  const parts = (d: Date) => {
    const f = new Intl.DateTimeFormat("en-CA", {
      timeZone, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    }).formatToParts(d);
    const get = (t: string) => Number(f.find((p) => p.type === t)?.value);
    return { y: get("year"), m: get("month"), d: get("day"), h: get("hour"), min: get("minute") };
  };
  const p = parts(now);
  // The zone's offset right now, in minutes (whole hours and the half-hour zones alike).
  const offset = Math.round((Date.UTC(p.y, p.m - 1, p.d, p.h, p.min) - Math.floor(now.getTime() / 60_000) * 60_000) / 60_000);
  const start = new Date(Date.UTC(p.y, p.m - 1, p.d + 1, 10, 0) - offset * 60_000);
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
