import { ar } from "./ar";
import { en } from "./en";
import { sq } from "./sq";
import type { LegalDoc, LegalSet } from "./types";

const SETS: Record<string, LegalSet> = { en, ar, sq };

export type LegalKind = "terms" | "privacy";
export const LEGAL_KINDS: readonly LegalKind[] = ["terms", "privacy"];

export interface LegalFacts {
  company: string;
  nipt: string;
  address: string;
  email: string;
  support: string;
}

/** The document in the visitor's language (English where a translation is not ready), with company facts filled in. */
export function legalDoc(locale: string, kind: LegalKind, facts: LegalFacts): { doc: LegalDoc; translated: boolean } {
  const set = SETS[locale] ?? en;
  const fill = (s: string) =>
    s.replaceAll("{company}", facts.company).replaceAll("{address}", facts.address)
      .replaceAll("{nipt}", facts.nipt ? `, NIPT ${facts.nipt}` : "").replaceAll("{email}", facts.email)
      .replaceAll("{support}", facts.support);
  const d = set[kind];
  return {
    doc: { title: d.title, intro: fill(d.intro), sections: d.sections.map((x) => ({ ...x, h: fill(x.h), p: x.p.map(fill) })) },
    translated: locale in SETS,
  };
}
