/** The hiring team's side of jobs: ranked applicants, the stages they move through, and why each one ranks where it does. */

export const STAGES = ["applied", "shortlisted", "interview", "offer", "hired"] as const;
export const STATUSES = [...STAGES, "rejected"] as const;
export type Stage = (typeof STAGES)[number];

export const STATUS_TONE: Record<string, string> = {
  applied: "bg-canvas text-ink-soft", shortlisted: "bg-cobalt-tint text-cobalt", interview: "bg-signal-tint text-ink",
  offer: "bg-trust-tint text-trust", hired: "bg-trust text-white", rejected: "bg-danger-tint text-danger", withdrawn: "bg-canvas text-ink-faint",
};

/** What the team sees of the fit, worked out from what the applicant sent (never their private wishes). */
export interface CandidateFit {
  skills?: string[];
  role?: boolean;
  experience?: "meets" | "close" | "below";
  years_needed?: number;
  languages_missing?: string[];
}

export interface ScreeningQ { id: string; text: string; kind: "yes_no" | "choice"; options: string[]; preferred?: string | null; must?: boolean }

export interface Applicant {
  id: string; display_name: string; avatar_key: string | null; conversation_id: string | null; status: string;
  matches: number; mismatches: number; note: string; created_at: string; status_changed_at: string | null;
  match_score: number | null; rank: number | null; must_missed: string[]; needs_visa: boolean | null; team_note: string;
  fit: CandidateFit | null;
  answers: { id: string; answer: string }[];
  profile: {
    full_name?: string; headline?: string; email?: string; phone?: string; location?: string; years_experience?: number;
    skills?: string[]; experience?: { title: string; company: string; from: string; to: string }[];
    education?: { degree: string; school: string; year: string }[]; languages?: { language: string; level: string }[];
  };
}

export interface ApplicantsPage {
  job: { id: string; title: string; screening: ScreeningQ[]; work_authorization: string[] };
  sort: "best" | "newest";
  items: Applicant[];
}

export interface HiringJob {
  id: string; title: string; code: string | null; status: string; created_at: string; published_at: string | null;
  expires_at: string | null; last_applied_at: string | null;
  total: number; new: number; shortlisted: number; interview: number; offer: number; hired: number; rejected: number;
  this_week: number; strong: number; need_visa: number;
}

export interface HiringTotals {
  total: number; new: number; shortlisted: number; interview: number; offer: number; hired: number;
  this_week: number; strong: number; need_visa: number; open_jobs: number;
}

/** True when the job is open to people who need a visa or a work permit. */
export function hiresAbroad(auth: string[]): boolean {
  return auth.includes("visa_sponsorship") || auth.includes("work_permit_support");
}

/** The stage before and after this one on the board (none before "applied", none after "hired"). */
export function neighbours(status: string): { prev: Stage | null; next: Stage | null } {
  const i = STAGES.indexOf(status as Stage);
  if (i < 0) return { prev: null, next: null };
  return { prev: STAGES[i - 1] ?? null, next: STAGES[i + 1] ?? null };
}

/** How many of a job's applicants are at this stage ("applied" is counted as "new"). */
export function stageCount(job: HiringJob, stage: Stage): number {
  return Number(stage === "applied" ? job.new : job[stage]);
}

export type FitLine = { tone: "good" | "warn" | "bad"; key: string; values?: Record<string, string | number> };

/** Why an applicant ranks where they do, good news first. */
export function fitLines(a: Pick<Applicant, "fit" | "matches" | "mismatches" | "must_missed">, langName: (code: string) => string): FitLine[] {
  const good: FitLine[] = [];
  const warn: FitLine[] = [];
  const f = a.fit;
  if (a.must_missed.length) warn.push({ tone: "bad", key: "whyMust", values: { n: a.must_missed.length } });
  if (f?.role) good.push({ tone: "good", key: "whyRole" });
  if (f?.skills) {
    if (f.skills.length) good.push({ tone: "good", key: "whySkills", values: { list: f.skills.join(", ") } });
    else warn.push({ tone: "warn", key: "whyNoSkills" });
  }
  if (f?.experience && f.years_needed != null) {
    const n = f.years_needed;
    if (f.experience === "meets") good.push({ tone: "good", key: "whyExpMeets", values: { n } });
    else warn.push({ tone: f.experience === "close" ? "warn" : "bad", key: f.experience === "close" ? "whyExpClose" : "whyExpBelow", values: { n } });
  }
  if (f?.languages_missing?.length) warn.push({ tone: "warn", key: "whyLangMissing", values: { list: f.languages_missing.map(langName).join(", ") } });
  const screened = a.matches + a.mismatches;
  if (screened) (a.mismatches ? warn : good).push({ tone: a.mismatches ? "warn" : "good", key: "whyScreening", values: { m: a.matches, total: screened } });
  return [...good, ...warn];
}
