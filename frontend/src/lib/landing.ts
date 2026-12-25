import type { Crumb, DealSlug, VehicleDealSlug } from "./types";

/** next-intl's t() for the "landing" namespace (server or client). */
type T = (key: string, values?: Record<string, string | number>) => string;

export const DEAL_SLUGS: readonly DealSlug[] = ["for-sale", "for-rent", "short-stay"];

/** "Apartments", "Residential property", or "Property" when no type is chosen. */
export function typeName(t: T, cat: { name?: string; leaf?: boolean } | null | undefined): string {
  if (!cat?.name) return t("all");
  return cat.leaf === false ? t("group", { name: cat.name }) : cat.name;
}

/** The page's H1 and title: "Apartments for rent in Tirana" in every language's own word order. */
export function landingTitle(t: T, deal: DealSlug, cat: { name?: string; leaf?: boolean } | null | undefined,
                             place: string | null | undefined, country?: string | null): string {
  const values = { type: typeName(t, cat), deal: t(`deal.${deal}`) };
  // With no city the country the reader picked names the page, so it never says "Albania" to someone in Italy.
  return place ? t("title", { ...values, place }) : country ? t("titleCountry", { ...values, country }) : t("titleAll", values);
}

/** Label of one breadcrumb on a listing or landing page. */
export function crumbLabel(t: T, c: Crumb): string {
  if (c.kind === "deal") return t("dealCrumb", { deal: t(`deal.${c.deal ?? "for-sale"}`) });
  if (c.kind === "type") return typeName(t, c);
  return c.name ?? "";
}

// --- vehicles: /vehicles/{deal}[/{type}][/{make}][/{city}[/{area}]] ------------------------------------------------

export const VEHICLE_DEAL_SLUGS: readonly VehicleDealSlug[] = ["for-sale", "for-rent", "long-term-rent"];

/** "Cars", "BMW Cars" (word order per language), or "Vehicles" when no type is chosen. */
export function vehicleTypeName(t: T, cat: { name?: string } | null | undefined, make?: string | null): string {
  const type = cat?.name ?? t("all");
  return make ? t("withMake", { make, type }) : type;
}

/** The vehicle page's H1 and title: "BMW Cars for sale in Tirana" in every language's own word order. */
export function vehicleLandingTitle(t: T, deal: VehicleDealSlug, cat: { name?: string } | null | undefined,
                                    make: string | null | undefined, place: string | null | undefined, country?: string | null): string {
  const values = { type: vehicleTypeName(t, cat, make), deal: t(`deal.${deal}`) };
  return place ? t("title", { ...values, place }) : country ? t("titleCountry", { ...values, country }) : t("titleAll", values);
}

/** Label of one breadcrumb on a vehicle listing or landing page (t: the "vehicleLanding" namespace). */
export function vehicleCrumbLabel(t: T, c: Crumb): string {
  if (c.kind === "deal") return t("dealCrumb", { deal: t(`deal.${c.deal ?? "for-sale"}`) });
  return c.name ?? "";
}

/** The name of the country the reader browses, in their language, or null when it can't be read. Server only. */
export async function countryName(locale: string): Promise<string | null> {
  const { api } = await import("./api");
  return api<{ name: string }>("/v1/geo/country", { locale, revalidate: 3600 }).then((c) => c.name ?? null).catch(() => null);
}
