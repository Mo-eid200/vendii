import { api } from "@/lib/api";

/** A city of the visitor's country, with the short address its own Stays and Rent a car page lives at. */
export type GoCity = { slug: string; path: string; name: string; popular: boolean };

type Place = { path: string; name: string; level: string; is_popular?: boolean };

/** The cities of the chosen country (cached an hour). The last part of a city's path is its address: al.tirana.tirana → tirana. */
export async function goCities(locale: string, opts: { noVisitor?: boolean } = {}): Promise<GoCity[]> {
  const places = await api<Place[]>("/v1/geo/locations", { query: { limit: 50 }, locale, revalidate: 3600, noVisitor: opts.noVisitor }).catch((): Place[] => []);
  const seen = new Set<string>();
  const out: GoCity[] = [];
  for (const p of places) {
    if (p.level !== "city") continue;
    const slug = p.path.split(".").at(-1) ?? "";
    if (!/^[a-z0-9-]+$/.test(slug) || seen.has(slug)) continue;
    seen.add(slug);
    out.push({ slug, path: p.path, name: p.name, popular: Boolean(p.is_popular) });
  }
  return out;
}

/** The city a short address names, or nothing. */
export async function goCity(locale: string, slug: string): Promise<GoCity | null> {
  const s = decodeURIComponent(slug).toLowerCase();
  return (await goCities(locale)).find((c) => c.slug === s) ?? null;
}
