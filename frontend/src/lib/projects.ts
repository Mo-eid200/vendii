/** New-build projects (off-plan): the shapes the API returns and the small rules the pages share. */
import type { ShowcaseLink } from "@/lib/types";

export const PROJECT_STAGES = ["planned", "under_construction", "completed"] as const;
export type ProjectStage = (typeof PROJECT_STAGES)[number];

/** Same list and order as the server's AMENITIES. */
export const AMENITIES = [
  "pool", "gym", "parking", "underground_parking", "elevator", "security", "concierge", "playground", "garden",
  "sea_view", "spa", "shops", "kindergarten", "generator", "smart_home", "ev_charging", "storage", "rooftop",
] as const;
export type Amenity = (typeof AMENITIES)[number];

/** The org kinds that can publish projects (as on the server). */
export const PROJECT_ORG_KINDS = ["developer", "real_estate_agency", "property_manager"];

export interface ProjectPhoto { id: string; thumb: string | null; card: string | null; full: string | null }
export interface PlanStep { label: string; percent: number; when?: string | null }
export interface ProjectUpdate {
  id: string; happened_on: string; progress: number | null; title: string; body: string | null; photos: ProjectPhoto[];
}
export interface ProjectDeveloper {
  name: string; handle: string | null; kind: string; verified: boolean; logo: string | null;
  other_projects?: number; has_phone?: boolean; has_whatsapp?: boolean;
}
export interface ProjectUnit {
  code: string; title: string; status: string; transaction_type: string;
  price: { amount: number; currency: string; period: string | null } | null;
  bedrooms: number | null; area_m2: number | null; photo: string | null;
}

export interface ProjectCard {
  slug: string; name: string; summary: string | null; stage: ProjectStage; progress: number;
  handover_on: string | null; country_code: string;
  point: { lat: number; lng: number } | null;
  location: { path: string; name: string } | null;
  cover: ProjectPhoto | null;
  developer: ProjectDeveloper;
  price_from: { amount: number; currency: string } | null;
  units_available: number;
  bedrooms: [number, number] | null;
}

export interface ProjectPage extends ProjectCard {
  description: string | null; original_locale: string; address: string | null; starts_on: string | null;
  units_total: number | null; floors: number | null; amenities: Amenity[]; payment_plan: PlanStep[];
  video: ShowcaseLink | null; tour: ShowcaseLink | null; photos: ProjectPhoto[]; updates: ProjectUpdate[];
  units: ProjectUnit[];
}

export interface ListingProject { slug: string; name: string; stage: ProjectStage; progress: number; handover_on: string | null }

/** The developer's own view of one project (editor). */
export interface MyProject {
  id: string; slug: string; name: string; status: "draft" | "published" | "hidden"; hidden_reason: string | null;
  summary: string | null; description: string | null; original_locale: string;
  location_id: string | null; location: { id: string; path: string; name_i18n: Record<string, string> } | null;
  address: string | null; lat: number | string | null; lng: number | string | null;
  stage: ProjectStage; progress: number; starts_on: string | null; handover_on: string | null;
  units_total: number | null; floors: number | null; amenities: Amenity[]; payment_plan: PlanStep[];
  video_url: string | null; tour_url: string | null; cover_media_id: string | null; photo_ids: string[];
  published_at: string | null; updated_at: string;
  units: { id: string; public_code: string; title: string; status: string }[];
  updates: ProjectUpdate[];
  photos: Record<string, ProjectPhoto>;
  missing: string[];
}

export interface MyProjectRow {
  id: string; slug: string; name: string; status: MyProject["status"]; stage: ProjectStage; progress: number;
  handover_on: string | null; published_at: string | null; updated_at: string; hidden_reason: string | null;
  photos: number; units: number; units_public: number;
}

export interface UnitCandidate {
  id: string; public_code: string; title: string; status: string; project_id: string | null;
  price_amount: number | null; price_currency: string | null; bedrooms: string | null;
}

/** What the payment plan adds up to; the server only accepts 100. */
export function planTotal(plan: PlanStep[]): number {
  return plan.reduce((n, s) => n + (Number.isFinite(s.percent) ? s.percent : 0), 0);
}

/** "Q2 2028" from an ISO date: how developers and buyers talk about handover. */
export function handoverQuarter(iso: string | null | undefined): { quarter: number; year: number } | null {
  if (!iso) return null;
  const m = /^(\d{4})-(\d{2})/.exec(iso);
  if (!m) return null;
  return { quarter: Math.floor((Number(m[2]) - 1) / 3) + 1, year: Number(m[1]) };
}

/** Bedrooms as buyers read them: "Studio", "2", "1–3". */
export function bedroomsLabel(range: [number, number] | null, studio: string): string | null {
  if (!range) return null;
  const show = (n: number) => (n === 0 ? studio : String(n));
  return range[0] === range[1] ? show(range[0]) : `${show(range[0])}–${range[1]}`;
}

/** The address a project is served at, as the server makes it (for a preview before saving). */
export function slugPreview(name: string): string {
  return name.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase()
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 60).replace(/-+$/, "");
}
