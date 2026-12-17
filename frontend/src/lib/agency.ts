import { API_URL, currentAccessToken, getActingAccount } from "./api";

/** Agency tools: listing feeds, the leads board and the public team. Mirrors listing/feeds.py and listing/agency.py. */

export const MANAGER_ROLES = ["owner", "admin", "manager"] as const;
export const SELLER_ROLES = ["owner", "admin", "manager", "agent"] as const;
export const LEAD_STAGES = ["new", "contacted", "viewing", "offer", "won", "lost"] as const;
export const FEED_INTERVALS = [6, 12, 24] as const;

export type LeadStage = (typeof LEAD_STAGES)[number];
export type FeedStatus = "active" | "paused" | "failing";

export function isManager(role: string | null | undefined): boolean {
  return (MANAGER_ROLES as readonly string[]).includes(role ?? "");
}

export function isSeller(role: string | null | undefined): boolean {
  return (SELLER_ROLES as readonly string[]).includes(role ?? "");
}

export interface FeedRunSummary {
  status: "running" | "ok" | "partial" | "failed";
  started_at: string; finished_at: string | null;
  items: number; created: number; updated: number; unchanged: number; removed: number; failed: number;
  error: string | null;
}

export interface Feed {
  id: string; name: string; url: string; format: "auto" | "xml" | "csv"; status: FeedStatus;
  interval_hours: number; auto_publish: boolean; on_missing: "pause" | "keep";
  next_run_at: string; run_requested: boolean; last_run_at: string | null; last_ok_at: string | null;
  failures: number; last_error: string | null; created_at: string;
  listings: number; problems: number; last_run: FeedRunSummary | null;
}

export interface FeedRun extends FeedRunSummary {
  id: string; trigger: "schedule" | "manual";
  errors: { ref: string; code: string; detail?: string }[];
}

export interface FeedItem {
  external_id: string; listing_id: string | null; error_code: string | null; error_detail: string | null;
  last_seen_at: string; removed_by_feed: boolean; photos_waiting: number;
  public_code: string | null; title: string | null; status: string | null;
}

export interface TeamPerson {
  user_id: string; role: string; title: string | null; show_on_profile: boolean;
  display_name: string | null; handle: string | null;
}

export interface Lead {
  source: "conversation" | "viewing"; source_id: string; listing_id: string; public_code: string; listing_title: string;
  created_at: string; activity_at: string; viewing_at: string | null; viewing_status: string | null;
  stage: LeadStage; assignee_user_id: string | null; assignee_name: string | null; note: string | null;
  stage_updated_at: string | null; contact_name: string; contact_handle: string | null;
}

export interface LeadsBoard {
  items: Lead[]; counts: Record<LeadStage, number>; team: TeamPerson[]; can_assign: boolean; days: number;
}

export interface PublicTeamMember {
  user_id: string; name: string; handle: string | null; title: string | null; role: string;
  picture: string | null; active_listings: number;
}

/** Where a lead is answered: the chat itself, or the viewing in the agency's calendar. */
export function leadHref(lead: Pick<Lead, "source" | "source_id">): string {
  return lead.source === "conversation" ? `/inbox?c=${lead.source_id}` : "/account/viewings";
}

/** The feed's health in one word, for the badge on its card. */
export function feedHealth(feed: Pick<Feed, "status" | "last_run" | "problems">): "paused" | "failing" | "waiting" | "warn" | "ok" {
  if (feed.status === "paused") return "paused";
  if (feed.status === "failing" || feed.last_run?.status === "failed") return "failing";
  if (!feed.last_run || feed.last_run.status === "running") return "waiting";
  if (feed.last_run.status === "partial" || feed.problems > 0) return "warn";
  return "ok";
}

/** The error code at the front of a stored "code: message" line. */
export function errorCode(line: string | null | undefined): string | null {
  if (!line) return null;
  const code = (line.split(":", 1)[0] ?? "").trim();
  return /^[a-z_]+$/.test(code) ? code : null;
}

/** Downloads the leads as a spreadsheet with the same filters as the board. */
export async function downloadLeads(query: { stage?: string; assignee?: string }): Promise<void> {
  const url = new URL("/v1/business/leads.csv", API_URL || window.location.origin);
  for (const [k, v] of Object.entries(query)) if (v) url.searchParams.set(k, v);
  const headers: Record<string, string> = {};
  const token = currentAccessToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  const acting = getActingAccount();
  if (acting) headers["X-Acting-Account"] = acting;
  const res = await fetch(url, { headers, credentials: "include" });
  if (!res.ok) throw new Error(`export failed (${res.status})`);
  const blob = await res.blob();
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "vendii-leads.csv";
  a.click();
  URL.revokeObjectURL(a.href);
}
