/** The career profile, how well a job fits it, and the person's applications: types and plain helpers. */

import type { JobRow } from "./types";

/** React Query key of the saved profile (one per locale, as place names are localized). */
export const CAREER_KEY = ["career"] as const;

export const WORK_MODES = ["on_site", "hybrid", "remote"] as const;
export const EMPLOYMENT_TYPES = ["full_time", "part_time", "contract", "freelance", "internship", "seasonal"] as const;
export type WorkMode = (typeof WORK_MODES)[number];
export type EmploymentType = (typeof EMPLOYMENT_TYPES)[number];

export interface CvProfile {
  full_name?: string; email?: string; phone?: string; location?: string; headline?: string; summary?: string;
  years_experience?: number; skills?: string[]; languages?: { language: string; level: string }[];
  education?: { degree: string; school: string; year: string }[];
  experience?: { title: string; company: string; from: string; to: string }[]; links?: string[];
}

export interface CareerProfile {
  profile: CvProfile;
  cv_asset_id: string | null;
  cv_name: string | null;
  target_roles: string[];
  locations: { id: string; name: string }[];
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  needs_visa: boolean;
  updated_at: string;
}

/** What PUT /v1/me/career takes: the whole profile, every time. */
export interface CareerInput {
  profile: CvProfile;
  cv_asset_id: string | null;
  cv_name: string | null;
  target_roles: string[];
  location_ids: string[];
  work_modes: WorkMode[];
  employment_types: EmploymentType[];
  needs_visa: boolean;
}

export type MatchLevel = "strong" | "good" | "fair" | "low";

export interface MatchReasons {
  skills?: string[];
  role?: boolean;
  experience?: "meets" | "close" | "below";
  years_needed?: number;
  languages_missing?: string[];
  place?: boolean;
  remote?: boolean;
  type?: boolean;
  visa?: "sponsors" | "permit_help" | "citizens_only" | "unknown";
}

export interface JobMatch { score: number; level: MatchLevel; reasons: MatchReasons }

export interface ForYouJob extends JobRow {
  company: { name: string; handle: string | null; avatar_key: string | null; kind: string | null } | null;
  match: JobMatch;
}

export interface MyApplication {
  id: string; status: string; created_at: string; updated_at: string; conversation_id: string | null;
  match_score: number | null; listing_id: string; code: string | null; title: string; job_status: string;
  company: string; company_handle: string | null;
}

/** The same bands the server uses, for a bare score (an application keeps only the number). */
export function levelOf(score: number): MatchLevel {
  return score >= 75 ? "strong" : score >= 55 ? "good" : score >= 35 ? "fair" : "low";
}

export const LEVEL_TONE: Record<MatchLevel, string> = {
  strong: "bg-trust-tint text-trust",
  good: "bg-cobalt-tint text-cobalt",
  fair: "bg-signal-tint text-ink",
  low: "bg-canvas text-ink-soft",
};

export type ReasonLine = { tone: "good" | "warn" | "bad"; key: string; values?: Record<string, string | number> };

/** The reasons behind a fit, as short lines to show: what fits first, then what doesn't. */
export function reasonLines(r: MatchReasons, languageName: (code: string) => string = (c) => c): ReasonLine[] {
  const good: ReasonLine[] = [];
  const warn: ReasonLine[] = [];
  if (r.skills?.length) good.push({ tone: "good", key: "skills", values: { list: r.skills.join(", ") } });
  if (r.role) good.push({ tone: "good", key: "role" });
  if (r.experience === "meets") good.push({ tone: "good", key: "experienceMeets" });
  else if (r.experience === "close") warn.push({ tone: "warn", key: "experienceClose", values: { n: r.years_needed ?? 0 } });
  else if (r.experience === "below") warn.push({ tone: "warn", key: "experienceBelow", values: { n: r.years_needed ?? 0 } });
  if (r.languages_missing) {
    if (r.languages_missing.length) warn.push({ tone: "warn", key: "languagesMissing", values: { list: r.languages_missing.map(languageName).join(", ") } });
    else good.push({ tone: "good", key: "languages" });
  }
  if (r.remote) good.push({ tone: "good", key: "remote" });
  else if (r.place === true) good.push({ tone: "good", key: "place" });
  else if (r.place === false) warn.push({ tone: "warn", key: "placeOff" });
  if (r.type === false) warn.push({ tone: "warn", key: "typeOff" });
  if (r.visa === "sponsors") good.push({ tone: "good", key: "visaSponsors" });
  else if (r.visa === "permit_help") good.push({ tone: "good", key: "visaPermit" });
  else if (r.visa === "citizens_only") warn.push({ tone: "bad", key: "visaCitizens" });
  else if (r.visa === "unknown") warn.push({ tone: "warn", key: "visaUnknown" });
  return [...good, ...warn];
}

/** "Python, SQL ,  python" → ["Python", "SQL"]: trimmed, no blanks, no repeats whatever the case. */
export function splitList(text: string, max = 40): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const raw of text.split(",")) {
    const v = raw.trim().replace(/\s+/g, " ");
    if (v && !seen.has(v.toLowerCase())) {
      seen.add(v.toLowerCase());
      out.push(v);
    }
  }
  return out.slice(0, max);
}

/** The saved profile as the editor sends it back (PUT replaces everything, so nothing may be dropped). */
export function toInput(c: CareerProfile): CareerInput {
  return {
    profile: c.profile, cv_asset_id: c.cv_asset_id, cv_name: c.cv_name, target_roles: c.target_roles,
    location_ids: c.locations.map((l) => l.id), work_modes: c.work_modes, employment_types: c.employment_types, needs_visa: c.needs_visa,
  };
}

/** Values the person typed win over what the CV read; the CV fills only what is still empty. */
export function mergeProfile(fromCv: CvProfile, typed: CvProfile): CvProfile {
  const kept = Object.fromEntries(Object.entries(typed).filter(([, v]) => v !== undefined && v !== "" && !(Array.isArray(v) && !v.length)));
  return { ...fromCv, ...kept };
}
