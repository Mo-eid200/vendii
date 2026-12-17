import type { AdminMeta } from "./admin";

export type DataSection = AdminMeta["sections"][number];
export type DataGroupKey = "daily" | "money" | "setup";

/** How the dashboard's data sections are grouped in the menu and on the "All data" page. */
export const SECTION_GROUPS: { key: DataGroupKey; sections: readonly string[] }[] = [
  { key: "daily", sections: ["people", "listings", "deals", "bookings", "safety", "messages"] },
  { key: "money", sections: ["money", "promotion"] },
  { key: "setup", sections: ["catalog", "places", "site", "team", "tech"] },
];

/** Splits the sections the API returned (only those this staff member may read) into the menu groups.
 *  A section the menu doesn't know yet goes at the end of "setup", so a new table is never hidden. */
export function groupSections(sections: DataSection[]): { key: DataGroupKey; sections: DataSection[] }[] {
  const placed = new Set(SECTION_GROUPS.flatMap((g) => g.sections));
  const byKey = new Map(sections.map((s) => [s.key, s]));
  return SECTION_GROUPS.map((g) => {
    const own = g.sections.map((k) => byKey.get(k)).filter((s): s is DataSection => Boolean(s));
    const extra = g.key === "setup" ? sections.filter((s) => !placed.has(s.key)) : [];
    return { key: g.key, sections: [...own, ...extra] };
  }).filter((g) => g.sections.length > 0);
}

/** Lower case, no accents, Arabic letter variants folded, so "Përdoruesit", "perdoruesit" and "إعلانات"/"اعلانات" match. */
export function normalize(text: string): string {
  return text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[\u064B-\u065F\u0670\u0640]/g, "")
    .replace(/[أإآٱ]/g, "ا")
    .replace(/ة/g, "ه")
    .replace(/ى/g, "ي")
    .replace(/[_\s]+/g, " ")
    .trim();
}

/** Keeps the tables whose name (in the reader's language or English) or key matches; a section whose own name
 *  matches keeps all its tables. Sections left with nothing are dropped. */
export function filterSections(sections: DataSection[], query: string, locale: string): DataSection[] {
  const q = normalize(query);
  if (!q) return sections;
  const hit = (label: Record<string, string> | null | undefined, key: string) =>
    [label?.[locale], label?.en, key].some((v) => v && normalize(v).includes(q));
  return sections
    .map((s) => (hit(s.title, s.key) ? s : { ...s, resources: s.resources.filter((r) => hit(r.title, r.key)) }))
    .filter((s) => s.resources.length > 0);
}

/** The section that holds the table open on screen, if any. */
export function sectionOfPath(sections: DataSection[], pathname: string): string | null {
  const m = /^\/admin\/r\/([^/]+)/.exec(pathname);
  if (!m) return null;
  return sections.find((s) => s.resources.some((r) => r.key === m[1]))?.key ?? null;
}
