// Shapes returned by the VENDII API (backend/src/vendii/modules/*/schemas.py).

export type I18nLabel = Record<string, string>;

export interface Money {
  amount: number | null; // minor units
  currency: string | null;
  period?: string | null;
  negotiable?: boolean;
  deposit_amount?: number | null;
}

export interface ListingCard {
  id: string;
  code: string;
  title: string;
  status: string;
  category_path: string;
  category_name: I18nLabel;
  transaction_type: "sale" | "rent_long" | "rent_short" | "job";
  price: Money;
  location: { path: string | null; name: I18nLabel | null; precision: string } | null;
  cover: { key: string; url?: string; w: number | null; h: number | null } | null;
  /** Up to six photos so cards can rotate through them. */
  images?: { key: string; w: number | null; h: number | null }[];
  /** Paid visibility: tier ribbon, add-on ribbons, flash deal. */
  promo?: Promo | null;
  /** Approximate pin (already fuzzed by the seller's chosen precision). */
  map?: { lat: number; lng: number; precision: string } | null;
  attributes: Record<string, unknown>;
  seller: {
    id?: string;
    name: string;
    kind: string;
    handle?: string | null;
    type?: SellerType;
    trust: number | null;
    badges?: string[];
    avatar_key?: string | null;
  } | null;
  promotion_level: number;
  published_at: string | null;
  distance_m?: number;
  /** The seller's one-line pitch shown on the card. */
  summary?: string | null;
  also?: number;             // other businesses offering the same item (shown once in search)
  views?: number | null;
  /** A price cut in the last 30 days that is still the price: the amount before it. */
  price_drop?: { from: number; at: string } | null;
  /** Real estate: what the listing has beyond photos (a video, a 3D tour, how many floor plans). */
  showcase?: { video?: boolean; tour?: boolean; plans?: number } | null;
  verified?: boolean | null;     // staff checked the property or vehicle
  /** A rental car whose every car is out right now: when the first one is free again. */
  rented_until?: string | null;
  /** A unit in a published new-build project. */
  project?: { slug: string; name: string; stage: string; handover_on: string | null } | null;
}

export interface SearchResponse {
  items: ListingCard[];
  next_cursor: string | null;
  total: number | "10000+" | null;
  /** Present on numbered-page requests. */
  page?: number;
  pages?: number;
}

export interface Listing {
  id: string;
  public_code: string;
  status: string;
  account_id: string;
  sector_key: string;
  category_id: string;
  category_path: string;
  transaction_type: "sale" | "rent_long" | "rent_short";
  schema_version: number;
  title: string;
  description: string;
  summary?: string;
  original_locale: string;
  translated: Record<string, string> | null;
  price: Money;
  location: {
    location_id: string;
    path: string;
    name: string;
    precision: "exact" | "approximate" | "area";
    lat: number | null;
    lng: number | null;
    address?: { street?: string; building?: string; postal_code?: string } | null;
    exact_lat?: number | null;
    exact_lng?: number | null;
  } | null;
  attributes: Record<string, unknown>;
  /** owner, individual_broker, agency, developer, dealer, business, … */
  seller_type?: string | null;
  /** Who is offering it, as buyers filter it. */
  seller_role?: "owner" | "broker" | "company" | null;
  /** Photos first (cover flagged), then the listing's video: kind "video", urls.video (MP4) and urls.poster. */
  media: { asset_id: string; is_cover: boolean; kind?: "image" | "video"; status: string; width: number | null; height: number | null;
           duration_ms?: number | null; urls: Record<string, string> }[];
  seller: {
    id: string;
    kind: string;
    display_name: string;
    name?: string;
    handle?: string | null;
    seller_type?: SellerType;
    avatar?: Images;
    verified?: boolean;
    badges?: string[];
    trust_score: number | null;
    rating: number | null;
    completed_deals?: number | null;
    response_rate?: number | null;
    median_response_minutes?: number | null;
    member_since?: string;
    license_status?: string | null;
  };
  views?: number;
  listing_badges?: string[];
  promo?: Promo;
  contact_options: { chat: boolean; phone: boolean; whatsapp: boolean };
  phone_hint?: string | null;
  /** Job posts: questions applicants answer (the preferred answer is only sent to the owner). */
  screening?: { id: string; text: string; kind: "yes_no" | "choice"; options: string[]; required: boolean; preferred?: string | null; must?: boolean }[];
  quality_score: number | null;
  published_at: string | null;
  is_owner: boolean;
  /** The viewer may change it: in a business, only the colleague who handles it or a manager. */
  can_edit?: boolean;
  stats: Record<string, number> | null;
  /** Real estate: the price it was listed at and every change since. */
  price_history?: PriceHistory | null;
  /** Real estate: the property landing pages it belongs to (deal → type → city → area). */
  breadcrumbs?: Crumb[];
  /** Real estate: video, 3D tour, floor plans and whether viewings can be booked. */
  showcase?: Showcase | null;
}

export interface ShowcaseLink { provider: string; url: string; embed: string }

export interface Showcase {
  video: ShowcaseLink | null;
  tour: ShowcaseLink | null;
  floor_plans: { asset_id: string; label: string | null; status: string; urls: Record<string, string> }[];
  viewings: { enabled: boolean; virtual: boolean };
}

export type ViewingKind = "viewing" | "virtual_viewing";
export type ViewingStatus = "proposed" | "rescheduled" | "confirmed" | "cancelled" | "completed" | "no_show";

export interface Viewing {
  id: string;
  kind: ViewingKind;
  status: ViewingStatus;
  side: "guest" | "host";
  starts_at: string;
  ends_at: string;
  timezone: string;
  note: string | null;
  cancel_reason: string | null;
  cancelled_by_me: boolean;
  /** Whose answer the request waits on. */
  awaiting: "you" | "them" | null;
  can_confirm: boolean;
  can_propose: boolean;
  can_cancel: boolean;
  can_record: boolean;
  /** Host side: another confirmed viewing already holds this time. */
  clash: boolean;
  /** Street and building, once an in-person viewing is confirmed. */
  address: string | null;
  listing: { id: string; code: string; title: string; cover_key: string | null; area: string | null };
  other: { id: string; name: string; handle: string | null } | null;
  created_at: string;
}

export interface ViewingSlots {
  available: boolean;
  is_host: boolean;
  timezone: string;
  slot_minutes: number;
  kinds: ViewingKind[];
  days: { date: string; slots: { start: string; end: string; free: boolean }[] }[];
  mine: Viewing | null;
}

export interface PriceHistory {
  currency: string;
  listed: { amount: number | null; at: string };
  changes: { from: number | null; to: number | null; at: string; change_pct: number | null }[];
}

export type DealSlug = "for-sale" | "for-rent" | "short-stay";
export type VehicleDealSlug = "for-sale" | "for-rent" | "long-term-rent";

export interface Crumb {
  kind: "deal" | "type" | "make" | "city" | "area";
  deal?: DealSlug | VehicleDealSlug;
  name?: string;
  /** For a type: false for a group such as "Residential". */
  leaf?: boolean;
  /** Landing page path under /property (or /vehicles), e.g. "for-rent/apartments/tirana". */
  path: string;
}

export interface LandingLink {
  name?: string;
  slug?: string;
  deal?: DealSlug | VehicleDealSlug;
  tx?: string;
  depth?: number;
  leaf?: boolean;
  count: number;
  path: string;
  current: boolean;
}

export interface LandingPage {
  path: string;
  sector?: "real_estate" | "vehicles";
  deal: DealSlug;
  tx: "sale" | "rent_long" | "rent_short";
  category: { path: string; slug: string; name: string; depth: number; leaf: boolean } | null;
  /** Vehicles only: the make (brand) the page is narrowed to. */
  make?: { slug: string; name: string } | null;
  city: { path: string; slug: string; name: string } | null;
  area: { path: string; slug: string; name: string } | null;
  /** Query for /v1/search and the /search page. */
  search: Record<string, string>;
  count: number;
  indexable: boolean;
  updated_at: string | null;
  stats: { currency: string; unit: "minor"; period: "once" | "month" | "night" | "day"; count: number; p25: number; median: number; p75: number; per_m2_median?: number } | null;
  places: LandingLink[];
  types: LandingLink[];
  deals: LandingLink[];
  /** Vehicles only: makes with live listings on this page. */
  makes?: LandingLink[];
  breadcrumbs: Crumb[];
}

/** A vehicle landing page: the same shape, with vehicle deals. */
export type VehicleLandingPage = Omit<LandingPage, "deal"> & { deal: VehicleDealSlug };

export interface Category {
  id: string;
  sector_key: string;
  parent_id: string | null;
  slug: string;
  path: string;
  depth: number;
  name: string;
  name_i18n: I18nLabel;
  icon: string | null;
  is_leaf: boolean;
  transaction_types: string[];
}

export interface FieldOption {
  value: string;
  label: I18nLabel;
  parent?: string;
}

export interface FormField {
  key: string;
  widget: "text" | "textarea" | "number" | "switch" | "select" | "chips" | "date" | "year" | "measure" | "reference";
  label: I18nLabel;
  required: boolean;
  options?: FieldOption[];
  depends_on?: string;
  unit?: string;
  unit_kind?: string;
  display_units?: string[];
  min?: number;
  max?: number;
  default?: unknown;
  pii?: boolean;
}

export interface FilterField {
  key: string;
  widget: "range" | "select" | "multi_select" | "toggle" | "text";
  label: I18nLabel;
  data_type: string;
  options?: FieldOption[];
  depends_on?: string;
  unit?: string;
}

export interface UiSchemaForTx {
  groups: { key: string; fields: FormField[] }[];
  filters: FilterField[];
  card: string[];
  searchable: string[];
}

export interface CategorySchema {
  category_id: string;
  version: number;
  json_schema: Record<string, unknown>;
  ui_schema: { category: string; version: number; by_transaction_type: Record<string, UiSchemaForTx> };
}

export interface Location {
  id: string;
  path: string;
  level: string;
  name: string;
  parent_id: string | null;
  is_popular: boolean;
  lat?: number | null;
  lng?: number | null;
}

export interface Problem {
  type: string;
  title: string;
  status: number;
  code: string;
  details?: { fields?: { field: string; code: string; message: string }[]; [k: string]: unknown };
}

export interface Session {
  access_token: string;
  expires_in: number;
  account_id: string;
  /** Set when the sign-up opened a business: the account to act as from the first screen. */
  business_account_id?: string | null;
}

export interface Message {
  id: string;
  conversation_id: string;
  sender_account_id: string | null;
  sent_by: "human" | "agent" | "system";
  kind: string;
  body: string | null;
  translation?: string | null;
  payload?: { agent_name?: string; handoff?: boolean; session_id?: string; [k: string]: unknown };
  risk_flags: string[];
  client_message_id: string | null;
  created_at: string;
  deleted?: boolean;
  pending?: boolean;
  failed?: boolean;
  attachments?: Attachment[];
  /** Local preview while uploading (object URL), never sent. */
  localPreview?: string | null;
}

export interface Attachment {
  id: string;
  kind: "image" | "audio" | "document" | "video";
  mime_type: string;
  bytes: number;
  width: number | null;
  height: number | null;
  duration_ms: number | null;
  status: string;
  url: string | null;
  variants: Record<string, string>;
}

export interface ThreadListing {
  id: string;
  public_code: string;
  title: string;
  status: string;
  price_amount: number | null;
  price_currency: string | null;
  price_period: string | null;
  cover: Record<string, string> | string | null;
}

export interface Participant {
  account_id: string;
  role: string;
  display_name: string;
  handle: string | null;
  kind: string;
  picture: string | null;
  agent_enabled: boolean;
  agent_name: string | null;
}

export interface ThreadPage {
  items: Message[];
  next_before: string | null;
  peer_read_id: string | null;
  peer_delivered_id: string | null;
  participants: Participant[];
  my_agent: { enabled: boolean; name: string; mode: string } | null;
  listing?: ThreadListing | null;
  /** Why the chat no longer takes messages (the listing was sold, ended, removed…), or null while it is open. */
  closed?: string | null;
  pinned: boolean;
  archived: boolean;
  muted_until: string | null;
  agent_paused: boolean;
}

export interface Conversation {
  id: string;
  kind: string;
  listing_id: string | null;
  listing_code: string | null;
  title: string | null;
  cover: { key?: string; url?: string } | null;
  last_message_at: string | null;
  last_message_preview: string | null;
  last_message_id: string | null;
  last_sender_account_id: string | null;
  last_sent_by: "human" | "agent" | "system" | null;
  peer_read_id: string | null;
  peer_delivered_id: string | null;
  unread_count: number;
  pinned: boolean;
  archived: boolean;
  muted_until: string | null;
  agents_talking: boolean;
  others: { account_id: string; name: string; role: string; handle: string | null; kind: string; picture: string | null }[] | null;
}


// --- profiles ---------------------------------------------------------------------------------------------

export type SellerType = "private" | "broker" | "agency" | "developer" | "dealership" | "store" | "company";

export interface Images {
  small: string | null;
  medium: string | null;
  large: string | null;
}

export interface ProfileCard {
  id: string;
  handle: string | null;
  name: string;
  kind: "individual" | "organization";
  seller_type: SellerType;
  avatar: Images;
  trust_score: number | null;
  badges: string[];
  verified: boolean;
}

export interface Profile extends ProfileCard {
  tagline: string | null;
  bio: string | null;
  cover: { medium: string | null; large: string | null };
  languages: string[];
  city: string | null;
  public_address: string | null;
  map: { lat: number; lng: number } | null;
  opening_hours: Record<string, [string, string][]>;
  open_now: boolean | null;
  social_links: Record<string, string>;
  contact: { chat: boolean; phone: boolean; whatsapp: boolean };
  phone_hint?: string | null;
  license: { number: string | null; authority: string | null; status: string; expires_at: string | null } | null;
  organization: { legal_name: string; trade_name: string | null; kind: string; founded_year: number | null;
                  employees_range: string | null; website: string | null; team_size: number;
                  industry?: string | null; verified_domain?: string | null } | null;
  stats: { active_listings: number; completed_deals: number; review_count: number; rating: number | null;
           response_rate: number | null; median_response_minutes: number | null; member_since: string };
  specialties: string[];
  /** People following a business page (the count only). */
  followers?: number;
  /** Live listings by sector, for the page's tabs. */
  listing_counts?: Record<string, number>;
}

/** One open position on a company's Jobs tab; its fields arrive in the reader's language. */
export interface JobRow {
  id: string;
  code: string;
  title: string;
  category: string | null;
  location: string | null;
  published_at: string | null;
  salary: { amount: number; currency: string | null; period: string | null } | null;
  employment_type: string[];
  work_mode: string[];
  experience_level: string | null;
  visa_sponsorship: boolean;
  work_permit_support: boolean;
  promoted: boolean;
}

export interface FollowState {
  following: boolean;
  notify: boolean;
  followers: number;
}

export interface FollowedPage {
  profile: ProfileCard;
  notify: boolean;
  followed_at: string;
  open_jobs: number;
  live_listings: number;
}

export interface MyProfile {
  profile: Profile;
  completeness: { percent: number; missing: string[] };
  show_phone: boolean;
  is_public: boolean;
}

// --- seller tools -----------------------------------------------------------------------------------------

export interface ImportField {
  key: string;
  label: string;
  value: unknown;
  display: string;
  /** "page": the page's own data or labels · "text": read from the ad's text · "ai": matched by the AI */
  via: "page" | "text" | "ai";
  /** what the other site said: its label and value, or for the AI the words it quoted from the ad */
  source: { label: string; value: string } | null;
}

export interface ImportPreview {
  source: { url?: string; site?: string; text?: boolean; found: string[]; reader?: string | null };
  category: { id: string; path: string; sector: string; name: string } | null;
  transaction_type: string | null;
  period?: "month" | "day" | "week" | "year" | null;
  title: string | null;
  description: string | null;
  suggested_title: string | null;
  suggested_description: string | null;
  price: { amount_minor: number; currency: string } | null;
  attributes: Record<string, unknown>;
  fields?: ImportField[];
  specs?: { label: string; value: string; used: boolean }[];
  breadcrumbs?: string[];
  unmatched: Record<string, string | number | boolean>;
  missing_required: { key: string; label: string; widget: string }[];
  missing_recommended: { key: string; label: string; widget: string }[];
  location: { id: string; path: string; name: string } | null;
  point: { lat: number; lng: number } | null;
  images: string[];
  ai?: "used" | "off" | "failed" | "not_needed";
  warnings: string[];
}

export interface AssistTip {
  code: string;
  severity: "block" | "warn" | "tip";
  field?: string;
  label?: string;
  have?: number;
  recommended?: number;
  checklist?: string[];
}

export interface PriceInsight {
  basis: "per_m2" | "price";
  median: number;
  p25: number;
  p75: number;
  count: number;
  currency: string;
  area: string | null;
  position?: "low" | "fair" | "high";
  difference_pct?: number;
  estimate?: { low: number; mid: number; high: number };
}

export interface AssistResult {
  quality: number;
  tips: AssistTip[];
  suggested_title: string;
  suggested_description: string;
  photo_checklist: string[];
  price_insight: PriceInsight | null;
}

// --- promotions ---------------------------------------------------------------------------------------------

export type Tone = "blue" | "orange" | "red" | "halo" | "ink" | "signal" | "violet" | "teal" | "rose";

export interface Promo {
  tier?: { key: string; level: number; tone: Tone; text: I18nLabel; until: string } | null;
  ribbons?: { key: string; tone: Tone; text: I18nLabel }[];
  flash?: { price_amount: number; original_amount: number; currency: string; until: string } | null;
}

export interface PromoteCatalog {
  payments_open?: boolean;   // false → no payment can go through for this person yet (no card gateway)
  listing: { id: string; code: string; title: string; price_amount: number | null; price_currency: string | null };
  currency: string | null;
  durations: { key: string; hours: number; label: string }[];
  products: { key: string; kind: "tier" | "ribbon" | "flash" | "social"; level: number | null; tone: Tone; name: string;
              description: string; ribbon: string; benefits: string[]; prices: Record<string, number>;
              channels?: string[]; includes?: string[] }[];
  active: { product_key: string; kind: string; until: string }[];
  rules: { max_ribbons: number; flash_min_discount_pct: number; bundle_discount_pct: number };
  launch?: { pct: number; until: string | null };
  /** What the seller picked while posting, kept while the listing waited for review. */
  pick?: Partial<import("@/components/promote/PromoPicker").PromoSelection> | null;
  /** Prices above already include VAT at this rate (they are stored net in the dashboard). */
  vat?: { pct: number; prices_include_vat: boolean };
  /** The listing's search card, previewed with the options being picked. */
  card?: ListingCard | null;
}

export interface PromoteQuote {
  currency: string;
  subtotal: number;
  discount: number;
  total: number;
  lines: { product_key: string; kind: string; duration_key: string; hours: number; amount: number }[];
}

// --- negotiations, agents, hunts ----------------------------------------------------------------------------
export type Side = "buyer" | "seller";
export type Strategy = "firm" | "balanced" | "flexible";

export interface NegotiationRow {
  id: string;
  status: "open" | "agreed" | "no_agreement" | "cancelled" | "expired" | "escalated_to_humans";
  currency: string;
  list_amount: number | null;
  agreed_amount: number | null;
  round: number;
  max_rounds: number;
  deadline_at: string | null;
  opened_at: string;
  updated_at: string;
  buyer_mode: "manual" | "assisted" | "agent";
  seller_mode: "manual" | "assisted" | "agent";
  pending_offer_id: string | null;
  buyer_confirmed_at: string | null;
  seller_confirmed_at: string | null;
  from_hunt: boolean;
  my_side: Side;
  listing_id: string;
  public_code: string;
  title: string;
  price_amount: number | null;
  price_currency: string | null;
  cover: { key?: string; url?: string } | null;
  counterpart_name: string;
  counterpart_handle: string | null;
  last_amount: number | null;
  last_side: Side | null;
  last_made_by: "human" | "agent" | null;
  last_status: string | null;
  deal_id: string | null;
  needs_me: boolean;
}

export interface Offer {
  id: string;
  round: number;
  from_side: Side;
  made_by: "human" | "agent";
  amount: number;
  currency: string;
  kind: "offer" | "counter_offer" | "final_offer";
  status: "pending" | "accepted" | "rejected" | "countered" | "expired" | "withdrawn" | "awaiting_approval";
  created_at: string;
}

export interface NegotiationView extends NegotiationRow {
  conversation_id: string;
  offers: Offer[];
  timeline: { event: string; actor_side: Side | "system" | null; actor_kind: string; offer_id: string | null; data: Record<string, unknown>; created_at: string }[];
  my_agent: { strategy: Strategy; status: string; opening_amount: number; reply_delay_minutes: number; next_step_at: string | null } | null;
}

export interface Hunt {
  id: string;
  saved_search_id: string;
  search_name: string | null;
  natural_query: string | null;
  currency: string;
  opening_discount_bps: number;
  strategy: Strategy;
  max_open: number;
  status: "active" | "paused" | "ended";
  negotiations_started: number;
  open_now: number;
  agreed: number;
  reply_delay_minutes: number;
  negotiations_total: number;
  best_price: number | null;     // the sellers' latest prices across this hunt: lowest…
  highest_price: number | null;  // …and highest
}

/** The seller's agent on one listing, with the report of every negotiation on it. */
/** One of my listings with its agent, for the messages bar's gear. The lowest price never comes back. */
export interface MyListingAgent {
  id: string; title: string; public_code: string; price_amount: number | null; price_currency: string | null; negotiable: boolean;
  agent_status: "active" | "paused" | null; strategy: Strategy | null; min_step_amount: number | null; first_step_amount: number | null;
  reply_delay_minutes: number | null; negotiations_started: number; floor_set: boolean;
}

/** A listing chat where the buyer bargained with the AI agent, for the owner's list (best offer first). */
export interface ChatOffer {
  conversation_id: string; buyer_name: string; best_offer: number | null; our_price: number | null; rung: number;
  waiting: boolean; taken_over: boolean; updated_at: string;
}
export interface ChatOffers { space: string; currency: string | null; asking: number | null; chats: ChatOffer[] }

export interface ListingAgentInfo {
  active: boolean;
  strategy?: Strategy;
  reply_delay_minutes?: number;
  negotiations_started?: number;
  report: {
    highest_offer: number | null;
    lowest_offer: number | null;
    negotiations: {
      id: string;
      status: string;
      round: number;
      max_rounds: number;
      agreed_amount: number | null;
      currency: string;
      seller_mode: string;
      counterpart_name: string;
      best_offer: number | null;
      lowest_offer: number | null;
      my_last_offer: number | null;
      offers: number;
    }[];
  };
}

// --- plans, allowances, team workspace -------------------------------------------------------------------
export type Metric = "agent_negotiations" | "ai_credits";

export interface Plan {
  key: string;
  name: string;
  description: string;
  audience: "individual" | "organization";
  price_amount: number;        // with VAT
  price_net?: number;
  vat?: number;
  currency: string;
  interval: "month" | "year";
  is_default: boolean;
  agent_negotiations: number | null; // null = no limit
  ai_credits: number | null;
  workspace: boolean;
  workspace_plan: string | null;
  photos_per_listing: number | null; // null = platform cap only
}

export interface Meter { used: number; limit: number | null; left: number | null }

export interface MyPlan {
  account: { id: string; kind: "individual" | "organization"; name: string };
  plan: (Plan & { subscription_id: string | null; status: string | null; ends_at: string | null; cancel_at_period_end: boolean }) | null;
  meters: Record<Metric, Meter>;
  resets_at: string;
  options: Plan[];
  history: { id: string; public_code: string; plan_key: string; status: string; amount: number; currency: string;
             current_period_start: string; current_period_end: string; provider: string | null; created_at: string }[];
}

export interface Workspace {
  account_id: string;
  name: string;
  role: string;
  can_manage: boolean;
  available: boolean;
  included: boolean;
  plan: string | null;
  workspace: { tenant_id: string; plan_id: string; status: "active" | "suspended"; last_synced_at: string | null; created_at: string } | null;
  embed_base: string | null;
}

export type VerificationMethod = "documents" | "visit";
export type VerificationStatus = "pending" | "verified" | "rejected" | "withdrawn" | "expired";

export interface ListingVerification {
  id: string;
  method: VerificationMethod;
  status: VerificationStatus;
  note: string | null;
  reason: string | null;
  decided_at: string | null;
  expires_at: string | null;
  expired_reason: "time" | "listing_changed" | null;
  created_at: string;
  documents: number;
}

export interface VerificationFile {
  asset_id: string;
  kind: "image" | "document";
  mime_type: string;
  status: string;
  url: string;
  thumb: string | null;
}

export interface ListingVerificationState {
  listing_id: string;
  eligible: boolean;
  verified: boolean;
  current: ListingVerification | null;
  files: VerificationFile[];
  attempts_left: number | null;
}

// --- renting: stays by the night or month, applications for a yearly lease -------------------------------------

export type RentalMode = "daily" | "monthly" | "yearly";
export type RentalDocKind = "id" | "income" | "employment" | "references" | "guarantor";
export type BookingStatus = "requested" | "accepted" | "declined" | "cancelled" | "expired" | "completed";
export type ApplicationStatus = "submitted" | "shortlisted" | "approved" | "agreed" | "declined" | "withdrawn";

export interface RentalTermsPublic {
  mode: RentalMode;
  min_stay: number;
  max_stay: number | null;
  max_guests: number | null;
  check_in_from: string | null;
  check_out_until: string | null;
  cleaning_fee: number | null;
  deposit_amount: number | null;
  notice_days: number;
  horizon_days: number;
  house_rules: string | null;
  require_viewing: boolean;
  documents: RentalDocKind[];
}

export interface RentalTerms extends RentalTermsPublic {
  enabled: boolean;
  custom: boolean;
  modes: RentalMode[];
  ical: boolean;
  ical_token: string | null;
  price: { amount: number | null; currency: string | null; period: string | null };
  blocked: { id: string; start: string; end: string; note: string | null }[];
}

export interface RentalListingRef {
  id: string;
  code: string;
  title: string;
  cover_key: string | null;
  area: string | null;
}

export interface RentalPerson { id: string; name: string; handle: string | null }

export interface StayBooking {
  id: string;
  code: string;
  type: "booking";
  mode: "daily" | "monthly";
  status: BookingStatus;
  side: "guest" | "host";
  start: string;
  end: string;
  units: number;
  guests: number;
  price: { amount: number | null; currency: string | null; period: string | null };
  cleaning_fee: number | null;
  estimate: { amount: number | null; currency: string | null };
  deposit_amount: number | null;
  check_in_from: string | null;
  check_out_until: string | null;
  message: string | null;
  respond_by: string;
  closed_reason: "dates_taken" | "listing_closed" | "no_answer" | "stay_started" | null;
  decline_reason: string | null;
  cancel_reason: string | null;
  cancelled_by_me: boolean;
  can_accept: boolean;
  can_decline: boolean;
  can_cancel: boolean;
  address: string | null;
  listing: RentalListingRef;
  other: RentalPerson | null;
  created_at: string;
}

export interface RentalLease {
  rent_amount: number;
  currency: string;
  deposit_amount: number | null;
  start_on: string;
  term_months: number;
  notes: string | null;
  proposed_at: string;
}

export interface RentalDocument {
  asset_id: string;
  kind: string;
  mime_type: string;
  url: string;
  thumb: string | null;
  doc_kind: RentalDocKind | "other";
}

export interface RentalApplication {
  id: string;
  code: string;
  type: "application";
  mode: "yearly";
  status: ApplicationStatus;
  side: "guest" | "host";
  move_in: string;
  term_months: number;
  occupants: number;
  pets: boolean;
  employment: string | null;
  income: { amount: number; currency: string } | null;
  message: string | null;
  documents: RentalDocument[];
  documents_count: number;
  documents_purged: boolean;
  viewing: { at: string; status: string; kind: string } | null;
  lease: RentalLease | null;
  decline_reason: string | null;
  closed_reason: "let_to_other" | "listing_closed" | null;
  can_shortlist: boolean;
  can_approve: boolean;
  can_decline: boolean;
  can_agree: boolean;
  can_withdraw: boolean;
  address: string | null;
  price: { amount: number | null; currency: string | null; period: string | null };
  listing: RentalListingRef;
  other: RentalPerson | null;
  created_at: string;
  decided_at: string | null;
  agreed_at: string | null;
}

export interface RentalInfo {
  available: boolean;
  is_host?: boolean;
  mode: RentalMode | null;
  terms?: RentalTermsPublic;
  timezone?: string;
  today?: string;
  unit_price?: { amount: number; currency: string } | null;
  busy?: { start: string; end: string }[];
  mine?: StayBooking | RentalApplication | null;
  viewed?: boolean;
  can_apply?: boolean;
}

// --- mediation (real estate): a VENDII mediator between the buyer or tenant and the seller's side ---------------
export type MediationStatus = "requested" | "active" | "completed" | "declined" | "cancelled" | "expired";
export type MediationStage = "intake" | "documents" | "terms" | "contract" | "handover" | "done";
export type MediationSide = "client" | "listing" | "staff";
export interface MediationFee {
  amount: number; currency: string; paid_by: "buyer" | "seller" | "split"; note?: string | null;
  /** A percentage of the price (2.5 = 2.5%), with its optional floor and cap in minor units; null for a fixed fee. */
  percent?: number | null; min?: number | null; max?: number | null;
}
export interface MediationQuote {
  available: boolean; kind: "sale" | "rent" | null; fee: MediationFee | null; response_days: number;
  is_listing_side: boolean; mine: { id: string; code: string; status: MediationStatus; stage: MediationStage } | null;
}
export interface MediationPerson { name: string | null; handle: string | null }
export interface MediationMessage {
  id: string; side: MediationSide | "system"; mine: boolean; author: string | null; body: string | null;
  event: string | null; params: Record<string, unknown>; created_at: string;
}
export interface MediationDocument {
  id: string; label: string; side: MediationSide; mine: boolean; kind: string; mime_type: string; url: string;
  thumb: string | null; created_at: string;
}
export interface MediationCase {
  id: string; code: string; kind: "sale" | "rent"; status: MediationStatus; stage: MediationStage; side: MediationSide;
  listing: { id: string; code: string; title: string; cover_key: string | null; area: string | null };
  client: MediationPerson; owner: MediationPerson; broker: MediationPerson | null; mediator: { name: string | null } | null;
  price: { amount: number | null; currency: string | null }; agreed_amount: number | null;
  fee: MediationFee & { status: "due" | "paid" | "waived"; reference: string | null };
  message: string | null; respond_by: string; accepted_at: string | null; closed_at: string | null;
  closed_by: "client" | "listing" | "staff" | "system" | null; close_reason: string | null; created_at: string;
  last_message_at: string; unread: boolean;
  can: { accept: boolean; decline: boolean; cancel: boolean; message: boolean; upload: boolean };
  messages?: MediationMessage[]; documents?: MediationDocument[];
  steps?: MediationStage[]; staff?: { user_id: string; name: string | null; me: boolean }[];
}
