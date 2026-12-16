import type { Crumb, DealSlug } from "./types";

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
                             place: string | null | undefined): string {
  const values = { type: typeName(t, cat), deal: t(`deal.${deal}`) };
  return place ? t("title", { ...values, place }) : t("titleCountry", values);
}

/** Label of one breadcrumb on a listing or landing page. */
export function crumbLabel(t: T, c: Crumb): string {
  if (c.kind === "deal") return t("dealCrumb", { deal: t(`deal.${c.deal ?? "for-sale"}`) });
  if (c.kind === "type") return typeName(t, c);
  return c.name ?? "";
}
