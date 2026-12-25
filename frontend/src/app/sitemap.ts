import type { MetadataRoute } from "next";
import { api } from "@/lib/api";
import { locales } from "@/i18n/routing";
import { goCities } from "@/lib/goCities";

/** Every live listing, seller, section, property and vehicle landing page and new-build project, in every language (with hreflang alternates).
 * Rebuilt every 15 min. */
export const revalidate = 900;

const SITE = (process.env.NEXT_PUBLIC_SITE_URL || "https://vendii.net").replace(/\/$/, "");

type Map = {
  listings: { code: string; updated_at: string | null }[];
  sellers: { handle: string; updated_at: string | null }[];
  sectors: string[];
  /** Property landing pages with enough live listings, e.g. "for-rent/apartments/tirana". */
  landings?: { path: string; count: number; updated_at: string | null }[];
  /** Vehicle landing pages, e.g. "for-sale/cars/bmw/tirana". */
  vehicle_landings?: { path: string; count: number; updated_at: string | null }[];
  /** Published new-build projects. */
  projects?: { slug: string; updated_at: string | null }[];
};

function entry(path: string, lastModified?: string | null, priority = 0.5, changeFrequency: "daily" | "weekly" | "hourly" = "daily"): MetadataRoute.Sitemap[number] {
  const languages = Object.fromEntries(locales.map((l) => [l, `${SITE}/${l}${path}`]));
  return {
    url: `${SITE}/sq${path}`, lastModified: lastModified ? new Date(lastModified) : undefined, changeFrequency, priority,
    alternates: { languages: { ...languages, "x-default": `${SITE}/sq${path}` } },
  };
}

export default async function sitemap(): Promise<MetadataRoute.Sitemap> {
  const data = await api<Map>("/v1/site/sitemap", { revalidate, noVisitor: true }).catch(() => ({ listings: [], sellers: [], sectors: [] } as Map));
  const cities = await goCities("sq", { noVisitor: true });
  return [
    entry("", null, 1, "hourly"),
    ...data.sectors.map((s) => entry(`/search?sector=${s}`, null, 0.8, "hourly")),
    entry("/property", null, 0.8, "daily"),
    ...(data.landings ?? []).map((p) => entry(`/property/${p.path}`, p.updated_at, p.path.split("/").length <= 2 ? 0.8 : 0.6)),
    entry("/vehicles", null, 0.8, "daily"),
    ...(data.vehicle_landings ?? []).map((p) => entry(`/vehicles/${p.path}`, p.updated_at, p.path.split("/").length <= 2 ? 0.8 : 0.6)),
    entry("/stays", null, 0.8, "daily"),
    ...cities.map((c) => entry(`/stays/${c.slug}`, null, 0.7, "daily")),
    entry("/rent", null, 0.8, "daily"),
    ...cities.map((c) => entry(`/rent/${c.slug}`, null, 0.7, "daily")),
    entry("/projects", null, 0.7, "daily"),
    ...(data.projects ?? []).map((p) => entry(`/projects/${p.slug}`, p.updated_at, 0.7, "weekly")),
    entry("/pricing", null, 0.4, "weekly"),
    entry("/advertise", null, 0.4, "weekly"),
    ...data.listings.map((l) => entry(`/l/${l.code}`, l.updated_at, 0.7)),
    ...data.sellers.map((s) => entry(`/u/${encodeURIComponent(s.handle)}`, s.updated_at, 0.5, "weekly")),
  ];
}
