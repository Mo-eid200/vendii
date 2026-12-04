-- =============================================================================
-- VENDII — Foundation Database Schema
-- PostgreSQL 16+  (Neon compatible)
-- Version: 0.1.0 (Foundations + Phase 1: Real Estate & Vehicles)
-- Date: 2026-12-01
--
-- Conventions
--   * One Postgres schema per backend module. A module only writes its own schema.
--     Cross-module FKs are allowed for integrity, cross-module JOINs in app code are not
--     (read through the owning module's service or a read model).
--   * IDs: UUIDv7 (time-ordered) via core.uuid_v7(). Human-facing codes are separate columns.
--   * Money: BIGINT minor units (cents) + CHAR(3) ISO-4217 currency. Never FLOAT/NUMERIC for money.
--   * Time: TIMESTAMPTZ everywhere, stored in UTC. Local timezone kept as IANA text where needed.
--   * Enumerations: TEXT + CHECK constraints (not PG ENUM) so values can evolve with a migration-light path.
--   * Translatable platform labels: JSONB {"en": "...", "sq": "...", "ar": "..."}.
--     User-generated content translations live in i18n.content_translations.
--   * Measurements in listing attributes are stored in canonical SI units (m2, km, kW, kWh, kg)
--     and converted for display by locale.
--   * Soft delete only where business needs it (deleted_at). Everything else uses status.
--   * Every mutable table has created_at / updated_at (trigger core.touch_updated_at).
--   * Embedding dimension is fixed at 1024 here; change EMBED_DIM consistently if the model changes.
-- =============================================================================


-- -----------------------------------------------------------------------------
-- 0. Extensions
-- -----------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
CREATE EXTENSION IF NOT EXISTS ltree;
CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS vector;

-- -----------------------------------------------------------------------------
-- 1. Schemas (one per module)
-- -----------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS core;         -- shared functions, outbox, audit, idempotency
CREATE SCHEMA IF NOT EXISTS i18n;         -- languages, UI strings, glossary, content translations
CREATE SCHEMA IF NOT EXISTS geo;          -- countries, currencies, location hierarchy
CREATE SCHEMA IF NOT EXISTS identity;     -- users, accounts, organizations, auth, brokers, delegation
CREATE SCHEMA IF NOT EXISTS catalog;      -- sectors, categories, attributes, schemas, workflows
CREATE SCHEMA IF NOT EXISTS media;        -- uploaded assets and their analysis
CREATE SCHEMA IF NOT EXISTS listing;      -- listings and everything owned by a listing
CREATE SCHEMA IF NOT EXISTS search;       -- denormalized read models, embeddings, saved searches
CREATE SCHEMA IF NOT EXISTS messaging;    -- VENDII Messenger
CREATE SCHEMA IF NOT EXISTS negotiation;  -- negotiations, mandates, offers, timeline
CREATE SCHEMA IF NOT EXISTS deal;         -- deal rooms, agreements, documents, deal records
CREATE SCHEMA IF NOT EXISTS payment;      -- payments, ledger, commissions, plans
CREATE SCHEMA IF NOT EXISTS booking;      -- reservations, short-term bookings, calendars
CREATE SCHEMA IF NOT EXISTS scheduling;   -- appointments (viewings, test drives, inspections)
CREATE SCHEMA IF NOT EXISTS trust;        -- signals, scores, risk, reports, duplicates, trust graph
CREATE SCHEMA IF NOT EXISTS reputation;   -- reviews and reputation summaries
CREATE SCHEMA IF NOT EXISTS ai;           -- AI usage, agent, preferences, insights
CREATE SCHEMA IF NOT EXISTS notify;       -- notifications, preferences, push tokens
CREATE SCHEMA IF NOT EXISTS ads;          -- promotions (Phase 1) + campaigns (Phase 3)
CREATE SCHEMA IF NOT EXISTS admin;        -- staff roles, platform settings, homepage, feature flags
-- Reserved for later phases (no tables yet): jobs

-- -----------------------------------------------------------------------------
-- 2. Core functions
-- -----------------------------------------------------------------------------

-- UUIDv7: 48-bit unix ms timestamp + version 7 + variant + random.
CREATE OR REPLACE FUNCTION core.uuid_v7() RETURNS uuid
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  ts_ms bigint := floor(extract(epoch FROM clock_timestamp()) * 1000)::bigint;
  b     bytea  := gen_random_bytes(16);
BEGIN
  b := set_byte(b, 0, ((ts_ms >> 40) & 255)::int);
  b := set_byte(b, 1, ((ts_ms >> 32) & 255)::int);
  b := set_byte(b, 2, ((ts_ms >> 24) & 255)::int);
  b := set_byte(b, 3, ((ts_ms >> 16) & 255)::int);
  b := set_byte(b, 4, ((ts_ms >> 8)  & 255)::int);
  b := set_byte(b, 5, (ts_ms & 255)::int);
  b := set_byte(b, 6, (get_byte(b, 6) & 15) | 112);  -- version 7
  b := set_byte(b, 8, (get_byte(b, 8) & 63) | 128);  -- RFC 4122 variant
  RETURN encode(b, 'hex')::uuid;
END $$;

CREATE OR REPLACE FUNCTION core.touch_updated_at() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  NEW.updated_at := now();
  RETURN NEW;
END $$;

-- Immutable unaccent wrapper so it can be used in indexes.
CREATE OR REPLACE FUNCTION core.immutable_unaccent(text) RETURNS text
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS $$
  SELECT public.unaccent('public.unaccent'::regdictionary, $1)
$$;

-- Helper to attach the updated_at trigger.
CREATE OR REPLACE FUNCTION core.add_touch_trigger(tbl regclass) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  EXECUTE format(
    'CREATE TRIGGER trg_touch_updated_at BEFORE UPDATE ON %s FOR EACH ROW EXECUTE FUNCTION core.touch_updated_at()',
    tbl);
END $$;

-- -----------------------------------------------------------------------------
-- 3. core: outbox, audit, idempotency
-- -----------------------------------------------------------------------------

-- Transactional outbox: written in the SAME transaction as the state change.
-- A relay worker publishes rows to Redis Streams and marks published_at.
CREATE TABLE core.outbox_events (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  event_type      text NOT NULL,                 -- e.g. 'listing.published', 'offer.created'
  event_version   smallint NOT NULL DEFAULT 1,
  aggregate_type  text NOT NULL,                 -- 'listing', 'negotiation', 'deal', ...
  aggregate_id    uuid NOT NULL,
  actor_account_id uuid,                         -- who caused it (nullable for system)
  actor_kind      text NOT NULL DEFAULT 'user'
                  CHECK (actor_kind IN ('user','agent','system','staff')),
  payload         jsonb NOT NULL DEFAULT '{}'::jsonb,
  trace_id        text,
  occurred_at     timestamptz NOT NULL DEFAULT now(),
  published_at    timestamptz,
  attempts        int NOT NULL DEFAULT 0,
  last_error      text
);
CREATE INDEX ix_outbox_unpublished ON core.outbox_events (occurred_at) WHERE published_at IS NULL;
CREATE INDEX ix_outbox_aggregate ON core.outbox_events (aggregate_type, aggregate_id, occurred_at);

-- Append-only audit log for sensitive actions (agent actions, permission changes, price changes,
-- offer acceptance, staff moderation). Never updated, never deleted.
CREATE TABLE core.audit_log (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  occurred_at        timestamptz NOT NULL DEFAULT now(),
  actor_user_id      uuid,
  actor_account_id   uuid,
  on_behalf_of_account_id uuid,                  -- broker acting for owner, agent acting for user
  actor_kind         text NOT NULL CHECK (actor_kind IN ('user','agent','system','staff')),
  action             text NOT NULL,              -- 'offer.accept', 'listing.price_change', ...
  target_type        text NOT NULL,
  target_id          uuid,
  before             jsonb,
  after              jsonb,
  ip_hash            text,
  user_agent         text,
  trace_id           text
);
CREATE INDEX ix_audit_target ON core.audit_log (target_type, target_id, occurred_at DESC);
CREATE INDEX ix_audit_actor ON core.audit_log (actor_account_id, occurred_at DESC);

CREATE TABLE core.idempotency_keys (
  key            text PRIMARY KEY,
  account_id     uuid,
  request_hash   text NOT NULL,
  response_code  int,
  response_body  jsonb,
  created_at     timestamptz NOT NULL DEFAULT now(),
  expires_at     timestamptz NOT NULL DEFAULT now() + interval '24 hours'
);

-- -----------------------------------------------------------------------------
-- 4. i18n
-- -----------------------------------------------------------------------------
CREATE TABLE i18n.languages (
  code          text PRIMARY KEY,                -- BCP-47: 'en', 'sq', 'ar', 'it'
  name_native   text NOT NULL,
  name_en       text NOT NULL,
  direction     text NOT NULL DEFAULT 'ltr' CHECK (direction IN ('ltr','rtl')),
  is_active     boolean NOT NULL DEFAULT true,
  is_default    boolean NOT NULL DEFAULT false,
  sort_order    int NOT NULL DEFAULT 0,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_languages_default ON i18n.languages (is_default) WHERE is_default;
SELECT core.add_touch_trigger('i18n.languages');

-- UI / system strings managed from the Owner Dashboard (overrides the frontend JSON bundles).
CREATE TABLE i18n.ui_strings (
  namespace     text NOT NULL,                   -- 'common', 'listing', 'notifications', 'emails'
  key           text NOT NULL,
  locale        text NOT NULL REFERENCES i18n.languages(code),
  value         text NOT NULL,
  source        text NOT NULL DEFAULT 'human' CHECK (source IN ('human','ai','import')),
  status        text NOT NULL DEFAULT 'approved' CHECK (status IN ('draft','approved')),
  updated_by    uuid,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (namespace, key, locale)
);
SELECT core.add_touch_trigger('i18n.ui_strings');

-- Locked terminology: a term must always translate the same way (brand names, legal terms).
CREATE TABLE i18n.glossary_terms (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  term_key      text NOT NULL UNIQUE,            -- 'vendii_trust_score'
  translations  jsonb NOT NULL,                  -- {"en":"Trust Score","sq":"...","ar":"..."}
  do_not_translate boolean NOT NULL DEFAULT false,
  notes         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('i18n.glossary_terms');

-- Translations of user-generated content (listing title/description, reviews, ad copy, ...).
CREATE TABLE i18n.content_translations (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  entity_type   text NOT NULL,                   -- 'listing', 'review', 'org_profile', 'ad_creative'
  entity_id     uuid NOT NULL,
  field         text NOT NULL,                   -- 'title', 'description', 'body'
  locale        text NOT NULL REFERENCES i18n.languages(code),
  text          text NOT NULL,
  source        text NOT NULL CHECK (source IN ('original','ai','human')),
  model_key     text,                            -- set when source = 'ai'
  source_hash   text NOT NULL,                   -- hash of the original text; stale if original changes
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active','stale','rejected')),
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (entity_type, entity_id, field, locale)
);
CREATE INDEX ix_content_tr_entity ON i18n.content_translations (entity_type, entity_id);
SELECT core.add_touch_trigger('i18n.content_translations');

-- -----------------------------------------------------------------------------
-- 5. geo
-- -----------------------------------------------------------------------------
CREATE TABLE geo.currencies (
  code          char(3) PRIMARY KEY,             -- 'EUR', 'ALL', 'USD'
  name          text NOT NULL,
  minor_units   smallint NOT NULL DEFAULT 2,
  symbol        text NOT NULL,
  is_active     boolean NOT NULL DEFAULT true
);

-- Daily FX rates for cross-currency sorting/filtering (display only, never for settlement).
CREATE TABLE geo.fx_rates (
  base          char(3) NOT NULL REFERENCES geo.currencies(code),
  quote         char(3) NOT NULL REFERENCES geo.currencies(code),
  rate          numeric(20,10) NOT NULL,
  as_of         date NOT NULL,
  source        text NOT NULL,
  PRIMARY KEY (base, quote, as_of)
);

CREATE TABLE geo.countries (
  code              char(2) PRIMARY KEY,         -- ISO-3166-1 alpha-2
  name_i18n         jsonb NOT NULL,
  default_currency  char(3) NOT NULL REFERENCES geo.currencies(code),
  default_locale    text NOT NULL REFERENCES i18n.languages(code),
  supported_locales text[] NOT NULL DEFAULT '{}',
  phone_prefix      text NOT NULL,
  area_unit         text NOT NULL DEFAULT 'm2' CHECK (area_unit IN ('m2','ft2')),
  distance_unit     text NOT NULL DEFAULT 'km' CHECK (distance_unit IN ('km','mi')),
  timezone          text NOT NULL,               -- default IANA tz
  is_active         boolean NOT NULL DEFAULT false,
  launched_at       timestamptz,
  settings          jsonb NOT NULL DEFAULT '{}'::jsonb,  -- per-country rules (commission, legal flags)
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('geo.countries');

-- Location hierarchy managed from the Owner Dashboard:
-- country > region > city > district > area > neighborhood
CREATE TABLE geo.locations (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  country_code  char(2) NOT NULL REFERENCES geo.countries(code),
  parent_id     uuid REFERENCES geo.locations(id),
  level         text NOT NULL CHECK (level IN ('region','city','district','area','neighborhood')),
  slug          text NOT NULL,
  path          ltree NOT NULL,                  -- 'al.tirana.blloku'
  name_i18n     jsonb NOT NULL,                  -- {"sq":"Blloku","en":"Blloku"}
  aliases       text[] NOT NULL DEFAULT '{}',    -- spellings users type ("Bllok", "Block")
  centroid      geography(Point, 4326),
  boundary      geography(MultiPolygon, 4326),
  is_active     boolean NOT NULL DEFAULT true,
  is_popular    boolean NOT NULL DEFAULT false,
  sort_order    int NOT NULL DEFAULT 0,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (country_code, path)
);
CREATE INDEX ix_locations_path ON geo.locations USING gist (path);
CREATE INDEX ix_locations_parent ON geo.locations (parent_id);
CREATE INDEX ix_locations_centroid ON geo.locations USING gist (centroid);
CREATE INDEX ix_locations_boundary ON geo.locations USING gist (boundary);
CREATE INDEX ix_locations_aliases ON geo.locations USING gin (aliases);
SELECT core.add_touch_trigger('geo.locations');

-- Points of interest for "nearby services" (schools, hospitals, transport).
CREATE TABLE geo.points_of_interest (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  country_code  char(2) NOT NULL REFERENCES geo.countries(code),
  kind          text NOT NULL,                   -- 'school','hospital','bus_stop','supermarket',...
  name          text NOT NULL,
  point         geography(Point, 4326) NOT NULL,
  source        text NOT NULL DEFAULT 'osm',
  source_ref    text,
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_poi_point ON geo.points_of_interest USING gist (point);
CREATE INDEX ix_poi_kind ON geo.points_of_interest (kind);

-- -----------------------------------------------------------------------------
-- 6. identity
-- -----------------------------------------------------------------------------
CREATE TABLE identity.users (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  email              citext UNIQUE,
  email_verified_at  timestamptz,
  phone_e164         text,                       -- '+355691234567'
  phone_verified_at  timestamptz,
  password_hash      text,                       -- Argon2id; NULL for OAuth-only users
  status             text NOT NULL DEFAULT 'active'
                     CHECK (status IN ('active','restricted','suspended','deleted')),
  locale             text NOT NULL DEFAULT 'en' REFERENCES i18n.languages(code),
  currency           char(3) NOT NULL DEFAULT 'EUR' REFERENCES geo.currencies(code),
  country_code       char(2) REFERENCES geo.countries(code),
  timezone           text NOT NULL DEFAULT 'Europe/Tirane',
  mfa_enabled        boolean NOT NULL DEFAULT false,
  last_login_at      timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  deleted_at         timestamptz,
  CHECK (email IS NOT NULL OR phone_e164 IS NOT NULL)
);
-- A phone number can be VERIFIED by only one individual user at a time.
-- Shared numbers (family, company switchboard) are allowed unverified and become trust signals,
-- not hard blocks.
CREATE UNIQUE INDEX ux_users_verified_phone ON identity.users (phone_e164)
  WHERE phone_verified_at IS NOT NULL AND deleted_at IS NULL;
CREATE INDEX ix_users_phone ON identity.users (phone_e164);
SELECT core.add_touch_trigger('identity.users');

CREATE TABLE identity.auth_identities (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id         uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  provider        text NOT NULL CHECK (provider IN ('google','apple','microsoft','facebook')),
  provider_subject text NOT NULL,
  email           citext,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_subject)
);

CREATE TABLE identity.mfa_factors (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  kind          text NOT NULL CHECK (kind IN ('totp','sms','passkey')),
  secret_enc    bytea,                           -- app-level encrypted
  credential    jsonb,                           -- passkey public key etc.
  label         text,
  verified_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE identity.refresh_tokens (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  token_hash    text NOT NULL UNIQUE,            -- SHA-256 of the token
  family_id     uuid NOT NULL,                   -- rotation family; reuse => revoke family
  device_id     uuid,
  created_at    timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz NOT NULL,
  revoked_at    timestamptz,
  replaced_by   uuid
);
CREATE INDEX ix_refresh_user ON identity.refresh_tokens (user_id) WHERE revoked_at IS NULL;

-- Device/session signals (hashed). Used by trust, never shown to other users.
CREATE TABLE identity.devices (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id           uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  fingerprint_hash  text NOT NULL,               -- HMAC(TRUST_HMAC_KEY, raw fingerprint)
  platform          text CHECK (platform IN ('web','ios','android')),
  user_agent        text,
  first_seen_at     timestamptz NOT NULL DEFAULT now(),
  last_seen_at      timestamptz NOT NULL DEFAULT now(),
  last_ip_hash      text,
  UNIQUE (user_id, fingerprint_hash)
);
CREATE INDEX ix_devices_fp ON identity.devices (fingerprint_hash);

CREATE TABLE identity.otp_challenges (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  channel       text NOT NULL CHECK (channel IN ('sms','whatsapp','email')),
  destination   text NOT NULL,
  purpose       text NOT NULL CHECK (purpose IN ('login','verify_phone','verify_email','reset_password','step_up')),
  code_hash     text NOT NULL,
  attempts      smallint NOT NULL DEFAULT 0,
  expires_at    timestamptz NOT NULL,
  consumed_at   timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_otp_dest ON identity.otp_challenges (destination, created_at DESC);

CREATE TABLE identity.organizations (
  id                  uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  kind                text NOT NULL CHECK (kind IN
                        ('business','real_estate_agency','developer','dealership',
                         'property_manager','service_provider','other')),
  legal_name          text NOT NULL,
  trade_name          text,
  registration_number text,                      -- NUIS in Albania
  vat_number          text,
  country_code        char(2) NOT NULL REFERENCES geo.countries(code),
  industry            text,
  employees_range     text CHECK (employees_range IN ('1','2-10','11-50','51-200','201-1000','1000+')),
  website             text,
  about               text,
  about_locale        text REFERENCES i18n.languages(code),
  verified_at         timestamptz,
  recruitment_enabled boolean NOT NULL DEFAULT false,   -- Employment module (later phase)
  status              text NOT NULL DEFAULT 'active' CHECK (status IN ('active','restricted','suspended','closed')),
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (country_code, registration_number)
);
SELECT core.add_touch_trigger('identity.organizations');

CREATE TABLE identity.organization_members (
  organization_id uuid NOT NULL REFERENCES identity.organizations(id) ON DELETE CASCADE,
  user_id         uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  role            text NOT NULL CHECK (role IN ('owner','admin','manager','agent','member')),
  permissions     text[] NOT NULL DEFAULT '{}',  -- fine-grained overrides
  title           text,
  invited_by      uuid REFERENCES identity.users(id),
  joined_at       timestamptz NOT NULL DEFAULT now(),
  removed_at      timestamptz,
  PRIMARY KEY (organization_id, user_id)
);
CREATE INDEX ix_org_members_user ON identity.organization_members (user_id) WHERE removed_at IS NULL;

-- ACCOUNT = the marketplace actor. Every listing, message, offer, deal, review points to an account.
-- An individual user has exactly one personal account; an organization has exactly one account.
-- Individual and Business get identical marketplace capabilities; differences are feature flags.
CREATE TABLE identity.accounts (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  kind             text NOT NULL CHECK (kind IN ('individual','organization')),
  user_id          uuid UNIQUE REFERENCES identity.users(id),
  organization_id  uuid UNIQUE REFERENCES identity.organizations(id),
  handle           citext UNIQUE,                -- public profile slug
  display_name     text NOT NULL,
  avatar_media_id  uuid,                         -- FK added after media schema
  bio              text,
  languages        text[] NOT NULL DEFAULT '{}',
  country_code     char(2) REFERENCES geo.countries(code),
  home_location_id uuid REFERENCES geo.locations(id),
  status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active','restricted','suspended','closed')),
  features         text[] NOT NULL DEFAULT '{}', -- e.g. '{recruitment,ads_self_serve,managed_property}'
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CHECK ((kind = 'individual' AND user_id IS NOT NULL AND organization_id IS NULL)
      OR (kind = 'organization' AND organization_id IS NOT NULL AND user_id IS NULL))
);
SELECT core.add_touch_trigger('identity.accounts');

-- Contact channels shown on listings (per account), separate from login identity.
CREATE TABLE identity.contact_channels (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  kind          text NOT NULL CHECK (kind IN ('phone','whatsapp','email','website')),
  value         text NOT NULL,
  value_hash    text NOT NULL,                   -- HMAC for trust graph matching
  verified_at   timestamptz,
  is_public     boolean NOT NULL DEFAULT false,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_contact_hash ON identity.contact_channels (value_hash);

-- Identity / license / business verification records (manual or registry-backed).
CREATE TABLE identity.verifications (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  kind            text NOT NULL CHECK (kind IN ('email','phone','identity','business','broker_license','address')),
  status          text NOT NULL DEFAULT 'pending'
                  CHECK (status IN ('pending','in_review','verified','rejected','expired')),
  method          text NOT NULL CHECK (method IN ('otp','document_review','registry_api','third_party_kyc')),
  provider        text,                          -- KYC vendor or registry name
  provider_ref    text,
  evidence        jsonb NOT NULL DEFAULT '{}'::jsonb,  -- references to media ids, never raw ID numbers
  reviewed_by     uuid REFERENCES identity.users(id),
  decided_at      timestamptz,
  expires_at      timestamptz,
  notes           text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_verif_account ON identity.verifications (account_id, kind);
SELECT core.add_touch_trigger('identity.verifications');

CREATE TABLE identity.broker_profiles (
  account_id         uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  broker_type        text NOT NULL CHECK (broker_type IN
                       ('individual_broker','licensed_agent','agency','developer','property_manager')),
  agency_org_id      uuid REFERENCES identity.organizations(id),
  license_number     text,
  license_authority  text,
  license_country    char(2) REFERENCES geo.countries(code),
  -- 'verified_registry' ONLY when an official source confirmed it. Manual review => 'verified_manual'.
  license_status     text NOT NULL DEFAULT 'unverified'
                     CHECK (license_status IN ('unverified','pending','verified_manual','verified_registry','rejected','expired')),
  license_expires_at date,
  areas_covered      uuid[] NOT NULL DEFAULT '{}',  -- geo.locations ids
  specialties        text[] NOT NULL DEFAULT '{}',  -- 'rentals','luxury','commercial'
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('identity.broker_profiles');

-- Delegation: an owner (principal) authorizes a broker/agency (agent) to act for them.
CREATE TABLE identity.delegations (
  id                    uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  principal_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  agent_account_id      uuid NOT NULL REFERENCES identity.accounts(id),
  scope                 text NOT NULL CHECK (scope IN ('listing','account')),
  listing_id            uuid,                    -- FK added after listing schema
  permissions           text[] NOT NULL,         -- create_listing, edit_listing, answer_messages,
                                                 -- arrange_viewing, negotiate, manage_deal_room
  final_acceptance_by   text NOT NULL DEFAULT 'principal' CHECK (final_acceptance_by IN ('principal','agent')),
  status                text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','active','revoked','expired')),
  starts_at             timestamptz NOT NULL DEFAULT now(),
  ends_at               timestamptz,
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  CHECK (principal_account_id <> agent_account_id),
  CHECK (scope = 'account' OR listing_id IS NOT NULL)
);
CREATE INDEX ix_deleg_agent ON identity.delegations (agent_account_id) WHERE status = 'active';
CREATE INDEX ix_deleg_principal ON identity.delegations (principal_account_id) WHERE status = 'active';
SELECT core.add_touch_trigger('identity.delegations');

CREATE TABLE identity.blocks (
  blocker_account_id uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  blocked_account_id uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  created_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (blocker_account_id, blocked_account_id)
);

-- -----------------------------------------------------------------------------
-- 7. catalog: Dynamic Category Engine
-- -----------------------------------------------------------------------------

-- Workflow definitions as data: the state machine a sector's deals follow.
CREATE TABLE catalog.workflow_definitions (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  key           text NOT NULL,                   -- 'real_estate_sale', 'real_estate_rent_long',
                                                 -- 'short_term_stay', 'vehicle_sale', 'service_job'
  version       int NOT NULL,
  definition    jsonb NOT NULL,                  -- {states:[...], initial:'...', transitions:[{from,to,event,guard,actor}]}
  is_active     boolean NOT NULL DEFAULT false,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (key, version)
);

-- A sector = a top-level vertical with its own schema contract and default workflows.
CREATE TABLE catalog.sectors (
  key               text PRIMARY KEY,            -- 'real_estate','vehicles','electronics','jobs',...
  name_i18n         jsonb NOT NULL,
  icon              text,
  is_active         boolean NOT NULL DEFAULT false,
  launched_countries char(2)[] NOT NULL DEFAULT '{}',
  capabilities      text[] NOT NULL DEFAULT '{}',-- 'map','booking','negotiation','appointments','reservation'
  sort_order        int NOT NULL DEFAULT 0,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('catalog.sectors');

CREATE TABLE catalog.categories (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  sector_key    text NOT NULL REFERENCES catalog.sectors(key),
  parent_id     uuid REFERENCES catalog.categories(id),
  slug          text NOT NULL,
  path          ltree NOT NULL,                  -- 'vehicles.electric_vehicles.electric_cars'
  depth         smallint NOT NULL CHECK (depth BETWEEN 1 AND 4),
  name_i18n     jsonb NOT NULL,
  description_i18n jsonb,
  icon          text,
  is_active     boolean NOT NULL DEFAULT true,
  is_leaf       boolean NOT NULL DEFAULT true,   -- listings can only be created in leaf categories
  allowed_countries char(2)[],                   -- NULL = all active countries
  sort_order    int NOT NULL DEFAULT 0,
  current_schema_version int,                    -- latest published catalog.category_schemas.version
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (path)
);
CREATE INDEX ix_categories_path ON catalog.categories USING gist (path);
CREATE INDEX ix_categories_parent ON catalog.categories (parent_id);
SELECT core.add_touch_trigger('catalog.categories');

-- Global attribute dictionary. Same attribute can be reused across categories (e.g. 'price', 'year').
CREATE TABLE catalog.attribute_definitions (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  key             text NOT NULL UNIQUE,          -- snake_case, stable forever: 'bedrooms', 'mileage_km'
  data_type       text NOT NULL CHECK (data_type IN
                    ('text','long_text','integer','decimal','boolean','enum','multi_enum',
                     'date','year','measure','reference')),
  unit_kind       text CHECK (unit_kind IN ('area','length','distance','power','energy','volume','weight','duration')),
  canonical_unit  text,                          -- 'm2','km','kW','kWh','l','kg','min'
  label_i18n      jsonb NOT NULL,
  help_i18n       jsonb,
  validation      jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {"min":0,"max":50,"pattern":"..."}
  options_source  text CHECK (options_source IN ('static','attribute_options','external')),
  depends_on_attribute_id uuid REFERENCES catalog.attribute_definitions(id), -- model depends on brand
  is_pii          boolean NOT NULL DEFAULT false,-- e.g. VIN: hidden from public by default
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('catalog.attribute_definitions');

CREATE TABLE catalog.attribute_options (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  attribute_id    uuid NOT NULL REFERENCES catalog.attribute_definitions(id) ON DELETE CASCADE,
  value_key       text NOT NULL,                 -- 'bmw', 'automatic', 'fully_furnished'
  label_i18n      jsonb NOT NULL,
  parent_option_id uuid REFERENCES catalog.attribute_options(id), -- 'x5' under 'bmw'
  metadata        jsonb NOT NULL DEFAULT '{}'::jsonb,
  is_active       boolean NOT NULL DEFAULT true,
  sort_order      int NOT NULL DEFAULT 0,
  UNIQUE (attribute_id, parent_option_id, value_key)
);
CREATE INDEX ix_attr_opts_parent ON catalog.attribute_options (parent_option_id);

-- Which attributes a category uses, and how. Inherited down the tree unless overridden.
CREATE TABLE catalog.category_attributes (
  category_id     uuid NOT NULL REFERENCES catalog.categories(id) ON DELETE CASCADE,
  attribute_id    uuid NOT NULL REFERENCES catalog.attribute_definitions(id),
  is_required     boolean NOT NULL DEFAULT false,
  is_filterable   boolean NOT NULL DEFAULT false,
  filter_widget   text CHECK (filter_widget IN ('range','select','multi_select','toggle','text')),
  is_searchable   boolean NOT NULL DEFAULT false,
  show_in_card    boolean NOT NULL DEFAULT false,  -- key attributes on listing card
  form_group      text,                            -- 'basics','details','features','location'
  sort_order      int NOT NULL DEFAULT 0,
  validation_override jsonb,
  applies_to_transaction_types text[],             -- NULL = all
  is_inherited    boolean NOT NULL DEFAULT true,   -- children inherit this row
  PRIMARY KEY (category_id, attribute_id)
);

-- Compiled, immutable JSON Schema per category version.
-- Listings store the version they were validated against.
CREATE TABLE catalog.category_schemas (
  category_id     uuid NOT NULL REFERENCES catalog.categories(id) ON DELETE CASCADE,
  version         int NOT NULL,
  json_schema     jsonb NOT NULL,                -- Draft 2020-12, compiled with inheritance resolved
  ui_schema       jsonb NOT NULL,                -- form layout + filter layout for the frontend
  published_at    timestamptz NOT NULL DEFAULT now(),
  published_by    uuid REFERENCES identity.users(id),
  PRIMARY KEY (category_id, version)
);

-- Transaction types and which workflow each uses per category.
CREATE TABLE catalog.transaction_types (
  key           text PRIMARY KEY,                -- 'sale','rent_long','rent_short','lease','service','job'
  name_i18n     jsonb NOT NULL,
  price_period  text CHECK (price_period IN ('once','night','day','week','month','year','hour')),
  sort_order    int NOT NULL DEFAULT 0
);

CREATE TABLE catalog.category_transaction_types (
  category_id      uuid NOT NULL REFERENCES catalog.categories(id) ON DELETE CASCADE,
  transaction_type text NOT NULL REFERENCES catalog.transaction_types(key),
  workflow_key     text NOT NULL,                -- catalog.workflow_definitions.key (active version)
  PRIMARY KEY (category_id, transaction_type)
);

-- -----------------------------------------------------------------------------
-- 8. media
-- -----------------------------------------------------------------------------
CREATE TABLE media.assets (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  owner_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  uploaded_by      uuid NOT NULL REFERENCES identity.users(id),
  kind             text NOT NULL CHECK (kind IN ('image','video','audio','document')),
  purpose          text NOT NULL CHECK (purpose IN
                     ('listing','avatar','message','deal_document','verification','ad_creative','review')),
  storage_key      text NOT NULL UNIQUE,         -- R2 object key
  mime_type        text NOT NULL,
  bytes            bigint NOT NULL,
  width            int,
  height           int,
  duration_ms      int,
  sha256           text NOT NULL,                -- exact duplicate detection
  phash            bigint,                       -- 64-bit perceptual hash (images)
  dhash            bigint,                       -- 64-bit difference hash (images)
  status           text NOT NULL DEFAULT 'uploaded'
                   CHECK (status IN ('uploaded','processing','ready','rejected','deleted')),
  moderation       jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {nsfw:0.01, stock_photo:0.7, manipulated:0.1}
  analysis         jsonb NOT NULL DEFAULT '{}'::jsonb,  -- AI: detected objects, room type, car parts, damage
  exif_stripped    boolean NOT NULL DEFAULT false,
  is_private       boolean NOT NULL DEFAULT false,      -- verification docs, deal docs
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_assets_owner ON media.assets (owner_account_id, created_at DESC);
CREATE INDEX ix_assets_sha ON media.assets (sha256);
CREATE INDEX ix_assets_phash ON media.assets (phash) WHERE phash IS NOT NULL;
SELECT core.add_touch_trigger('media.assets');

CREATE TABLE media.variants (
  asset_id      uuid NOT NULL REFERENCES media.assets(id) ON DELETE CASCADE,
  variant       text NOT NULL,                   -- 'thumb_320','card_640','full_1600','webp_1600','poster'
  storage_key   text NOT NULL,
  width         int,
  height        int,
  bytes         bigint,
  PRIMARY KEY (asset_id, variant)
);

ALTER TABLE identity.accounts
  ADD CONSTRAINT fk_accounts_avatar FOREIGN KEY (avatar_media_id) REFERENCES media.assets(id);

-- -----------------------------------------------------------------------------
-- 9. listing
-- -----------------------------------------------------------------------------
CREATE TABLE listing.listings (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  public_code        text NOT NULL UNIQUE,       -- short shareable code, e.g. 'RE8K2QX'
  account_id         uuid NOT NULL REFERENCES identity.accounts(id),   -- owner / seller of record
  managed_by_account_id uuid REFERENCES identity.accounts(id),          -- broker/agency managing it
  created_by_user_id uuid NOT NULL REFERENCES identity.users(id),
  seller_type        text NOT NULL CHECK (seller_type IN
                       ('owner','private','individual_broker','licensed_agent','agency',
                        'developer','property_manager','dealer','business')),
  sector_key         text NOT NULL REFERENCES catalog.sectors(key),
  category_id        uuid NOT NULL REFERENCES catalog.categories(id),
  transaction_type   text NOT NULL REFERENCES catalog.transaction_types(key),
  schema_version     int NOT NULL,               -- catalog.category_schemas.version used to validate
  country_code       char(2) NOT NULL REFERENCES geo.countries(code),

  status             text NOT NULL DEFAULT 'draft' CHECK (status IN
                       ('draft','pending_review','active','paused','reserved','under_offer',
                        'sold','rented','expired','rejected','archived')),
  status_reason      text,

  title              text NOT NULL,
  description        text NOT NULL DEFAULT '',
  original_locale    text NOT NULL REFERENCES i18n.languages(code),

  price_amount       bigint,                     -- minor units; NULL = "price on request"
  price_currency     char(3) REFERENCES geo.currencies(code),
  price_period       text CHECK (price_period IN ('once','night','day','week','month','year','hour')),
  price_negotiable   boolean NOT NULL DEFAULT true,
  deposit_amount     bigint,                     -- rentals
  price_eur_minor    bigint,                     -- normalized for cross-currency sort (display only)

  location_id        uuid REFERENCES geo.locations(id),
  point              geography(Point, 4326),     -- exact (never exposed if precision != exact)
  public_point       geography(Point, 4326),     -- jittered/area centroid shown to public
  location_precision text NOT NULL DEFAULT 'approximate' CHECK (location_precision IN ('exact','approximate','area')),
  address            jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {street, building, floor_label, postal_code}

  attributes         jsonb NOT NULL DEFAULT '{}'::jsonb,   -- validated against category schema (SI units)
  contact_options    jsonb NOT NULL DEFAULT '{"chat":true,"phone":false,"whatsapp":false}'::jsonb,

  quality_score      smallint CHECK (quality_score BETWEEN 0 AND 100),
  duplicate_risk     smallint CHECK (duplicate_risk BETWEEN 0 AND 100),
  risk_level         text CHECK (risk_level IN ('low','medium','high')),
  promotion_level    smallint NOT NULL DEFAULT 0 CHECK (promotion_level BETWEEN 0 AND 5), -- denorm from ads

  published_at       timestamptz,
  expires_at         timestamptz,
  bumped_at          timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  deleted_at         timestamptz,

  FOREIGN KEY (category_id, schema_version) REFERENCES catalog.category_schemas (category_id, version),
  CHECK ((price_amount IS NULL) = (price_currency IS NULL))
);
CREATE INDEX ix_listings_account ON listing.listings (account_id, status);
CREATE INDEX ix_listings_managed ON listing.listings (managed_by_account_id, status) WHERE managed_by_account_id IS NOT NULL;
CREATE INDEX ix_listings_browse ON listing.listings (category_id, status, published_at DESC);
CREATE INDEX ix_listings_location ON listing.listings (location_id, status);
CREATE INDEX ix_listings_point ON listing.listings USING gist (public_point);
CREATE INDEX ix_listings_attrs ON listing.listings USING gin (attributes jsonb_path_ops);
CREATE INDEX ix_listings_expiry ON listing.listings (expires_at) WHERE status = 'active';
SELECT core.add_touch_trigger('listing.listings');

ALTER TABLE identity.delegations
  ADD CONSTRAINT fk_deleg_listing FOREIGN KEY (listing_id) REFERENCES listing.listings(id);

-- Typed projection of filterable attributes (maintained by the listing service on every write).
-- JSONB stays the source of truth; these tables make range/facet filters fast in Postgres.
CREATE TABLE listing.attr_numeric (
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  attribute_id  uuid NOT NULL REFERENCES catalog.attribute_definitions(id),
  value         numeric NOT NULL,
  PRIMARY KEY (listing_id, attribute_id)
);
CREATE INDEX ix_attr_num ON listing.attr_numeric (attribute_id, value);

CREATE TABLE listing.attr_option (
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  attribute_id  uuid NOT NULL REFERENCES catalog.attribute_definitions(id),
  option_key    text NOT NULL,
  PRIMARY KEY (listing_id, attribute_id, option_key)
);
CREATE INDEX ix_attr_opt ON listing.attr_option (attribute_id, option_key);

CREATE TABLE listing.listing_media (
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  asset_id      uuid NOT NULL REFERENCES media.assets(id),
  position      smallint NOT NULL,
  is_cover      boolean NOT NULL DEFAULT false,
  tag           text,                            -- 'living_room','kitchen','dashboard','odometer','front'
  caption       text,
  PRIMARY KEY (listing_id, asset_id)
);
CREATE UNIQUE INDEX ux_listing_cover ON listing.listing_media (listing_id) WHERE is_cover;

CREATE TABLE listing.stats (
  listing_id      uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  views           bigint NOT NULL DEFAULT 0,
  unique_viewers  bigint NOT NULL DEFAULT 0,
  saves           int NOT NULL DEFAULT 0,
  conversations   int NOT NULL DEFAULT 0,
  offers          int NOT NULL DEFAULT 0,
  phone_reveals   int NOT NULL DEFAULT 0,
  appointments    int NOT NULL DEFAULT 0,
  updated_at      timestamptz NOT NULL DEFAULT now()
);

-- Daily rollups for seller/advertiser analytics.
CREATE TABLE listing.stats_daily (
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  day           date NOT NULL,
  views         int NOT NULL DEFAULT 0,
  saves         int NOT NULL DEFAULT 0,
  conversations int NOT NULL DEFAULT 0,
  offers        int NOT NULL DEFAULT 0,
  phone_reveals int NOT NULL DEFAULT 0,
  PRIMARY KEY (listing_id, day)
);

CREATE TABLE listing.price_history (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  old_amount    bigint,
  new_amount    bigint,
  currency      char(3) NOT NULL,
  changed_by    uuid REFERENCES identity.users(id),
  changed_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_price_hist ON listing.price_history (listing_id, changed_at DESC);

CREATE TABLE listing.status_history (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  from_status   text,
  to_status     text NOT NULL,
  reason        text,
  changed_by    uuid,
  actor_kind    text NOT NULL DEFAULT 'user' CHECK (actor_kind IN ('user','agent','system','staff')),
  changed_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_status_hist ON listing.status_history (listing_id, changed_at DESC);

CREATE TABLE listing.saved_listings (
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  collection    text NOT NULL DEFAULT 'default',
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, listing_id)
);

-- -----------------------------------------------------------------------------
-- 10. search: read model + embeddings + saved searches / watches
-- -----------------------------------------------------------------------------

-- Denormalized search document, rebuilt by a consumer on listing.* events.
-- In Phase 2 the same document is pushed to OpenSearch through SearchPort.
CREATE TABLE search.listing_documents (
  listing_id       uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  country_code     char(2) NOT NULL,
  sector_key       text NOT NULL,
  category_path    ltree NOT NULL,
  transaction_type text NOT NULL,
  location_path    ltree,
  public_point     geography(Point, 4326),
  price_eur_minor  bigint,
  price_period     text,
  status           text NOT NULL,
  tsv              tsvector NOT NULL,            -- 'simple' + unaccent over title/description in ALL locales
  search_text      text NOT NULL,                -- for pg_trgm fuzzy matching
  locales          text[] NOT NULL,
  quality_score    smallint,
  trust_score      smallint,
  promotion_level  smallint NOT NULL DEFAULT 0,
  published_at     timestamptz,
  card             jsonb NOT NULL,               -- everything a result card needs (no extra queries)
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_sd_tsv ON search.listing_documents USING gin (tsv);
CREATE INDEX ix_sd_trgm ON search.listing_documents USING gin (search_text gin_trgm_ops);
CREATE INDEX ix_sd_cat ON search.listing_documents USING gist (category_path);
CREATE INDEX ix_sd_loc ON search.listing_documents USING gist (location_path);
CREATE INDEX ix_sd_point ON search.listing_documents USING gist (public_point);
CREATE INDEX ix_sd_rank ON search.listing_documents (country_code, status, promotion_level DESC, published_at DESC);
CREATE INDEX ix_sd_price ON search.listing_documents (country_code, transaction_type, price_eur_minor);

-- Vectors for listings (text), images, user taste profiles. One row per entity+kind+model.
CREATE TABLE search.embeddings (
  entity_type   text NOT NULL CHECK (entity_type IN ('listing','media','account_profile','saved_search')),
  entity_id     uuid NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('text','image','preference')),
  model_key     text NOT NULL,                   -- 'openqcore/embed-v1' — never mix models in one query
  embedding     vector(1024) NOT NULL,
  source_hash   text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (entity_type, entity_id, kind, model_key)
);
CREATE INDEX ix_emb_listing_text ON search.embeddings USING hnsw (embedding vector_cosine_ops)
  WHERE entity_type = 'listing' AND kind = 'text';
CREATE INDEX ix_emb_media_image ON search.embeddings USING hnsw (embedding vector_cosine_ops)
  WHERE entity_type = 'media' AND kind = 'image';

-- Saved searches double as "Smart Watch": the Agent monitors them and notifies.
CREATE TABLE search.saved_searches (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  name            text,
  natural_query   text,                          -- what the user typed/said
  structured_query jsonb NOT NULL,               -- parsed filters (output of AI parse + user edits)
  locale          text REFERENCES i18n.languages(code),
  notify          text NOT NULL DEFAULT 'instant' CHECK (notify IN ('off','instant','daily','weekly')),
  watch_events    text[] NOT NULL DEFAULT '{new_listing,price_drop}',  -- + better_match, status_change
  created_by      text NOT NULL DEFAULT 'user' CHECK (created_by IN ('user','agent')),
  last_run_at     timestamptz,
  last_match_at   timestamptz,
  is_active       boolean NOT NULL DEFAULT true,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_saved_search_acc ON search.saved_searches (account_id) WHERE is_active;
SELECT core.add_touch_trigger('search.saved_searches');

CREATE TABLE search.saved_search_hits (
  saved_search_id uuid NOT NULL REFERENCES search.saved_searches(id) ON DELETE CASCADE,
  listing_id      uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  reason          text NOT NULL,                 -- 'new_listing','price_drop','better_match','status_change'
  match_score     smallint,
  explanation     jsonb,                         -- "Why this matches you" chips
  notified_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (saved_search_id, listing_id, reason)
);

-- Query log for relevance tuning (anonymized after 90 days).
CREATE TABLE search.query_log (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid,
  session_id      text,
  natural_query   text,
  structured_query jsonb,
  locale          text,
  results_count   int,
  clicked_listing_ids uuid[],
  latency_ms      int,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_query_log_time ON search.query_log (created_at);

-- -----------------------------------------------------------------------------
-- 11. messaging: VENDII Messenger
-- -----------------------------------------------------------------------------
CREATE TABLE messaging.conversations (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  kind            text NOT NULL CHECK (kind IN ('direct','listing','group','deal','support','agent')),
  listing_id      uuid REFERENCES listing.listings(id),
  title           text,
  created_by_account_id uuid REFERENCES identity.accounts(id),
  last_message_at timestamptz,
  last_message_preview text,
  is_archived     boolean NOT NULL DEFAULT false,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
-- One listing conversation per buyer per listing (enforced in service via participants).
CREATE INDEX ix_conv_listing ON messaging.conversations (listing_id) WHERE listing_id IS NOT NULL;
SELECT core.add_touch_trigger('messaging.conversations');

CREATE TABLE messaging.participants (
  conversation_id     uuid NOT NULL REFERENCES messaging.conversations(id) ON DELETE CASCADE,
  account_id          uuid NOT NULL REFERENCES identity.accounts(id),
  role                text NOT NULL DEFAULT 'member'
                      CHECK (role IN ('buyer','seller','broker','member','admin','agent','support')),
  preferred_locale    text REFERENCES i18n.languages(code),  -- auto-translate incoming messages to this
  auto_translate      boolean NOT NULL DEFAULT true,
  last_read_message_id uuid,
  last_read_at        timestamptz,
  unread_count        int NOT NULL DEFAULT 0,
  muted_until         timestamptz,
  pinned              boolean NOT NULL DEFAULT false,
  joined_at           timestamptz NOT NULL DEFAULT now(),
  left_at             timestamptz,
  PRIMARY KEY (conversation_id, account_id)
);
CREATE INDEX ix_participants_account ON messaging.participants (account_id, conversation_id) WHERE left_at IS NULL;

-- Messages: high volume. Partition by month (pg_partman) once > ~50M rows.
CREATE TABLE messaging.messages (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  conversation_id   uuid NOT NULL REFERENCES messaging.conversations(id) ON DELETE CASCADE,
  sender_account_id uuid REFERENCES identity.accounts(id),   -- NULL for system messages
  sender_user_id    uuid REFERENCES identity.users(id),      -- the human behind an org account
  sent_by           text NOT NULL DEFAULT 'human' CHECK (sent_by IN ('human','agent','system')),
  kind              text NOT NULL CHECK (kind IN
                      ('text','image','video','voice','document','location','listing_card',
                       'offer','counter_offer','offer_response','appointment','agreement',
                       'deal_update','system')),
  body              text,
  body_locale       text REFERENCES i18n.languages(code),    -- detected language of body
  payload           jsonb NOT NULL DEFAULT '{}'::jsonb,      -- structured content (offer_id, appointment_id, lat/lng...)
  reply_to_id       uuid REFERENCES messaging.messages(id),
  client_message_id text,                                    -- idempotency from client (offline queue)
  risk_flags        text[] NOT NULL DEFAULT '{}',            -- 'off_platform_payment','phishing_link'
  edited_at         timestamptz,
  deleted_at        timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  UNIQUE (conversation_id, client_message_id)
);
CREATE INDEX ix_messages_conv ON messaging.messages (conversation_id, created_at DESC);
CREATE INDEX ix_messages_fts ON messaging.messages
  USING gin (to_tsvector('simple', core.immutable_unaccent(coalesce(body, ''))));

CREATE TABLE messaging.message_attachments (
  message_id    uuid NOT NULL REFERENCES messaging.messages(id) ON DELETE CASCADE,
  asset_id      uuid NOT NULL REFERENCES media.assets(id),
  position      smallint NOT NULL DEFAULT 0,
  PRIMARY KEY (message_id, asset_id)
);

CREATE TABLE messaging.message_translations (
  message_id    uuid NOT NULL REFERENCES messaging.messages(id) ON DELETE CASCADE,
  locale        text NOT NULL REFERENCES i18n.languages(code),
  text          text NOT NULL,
  model_key     text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (message_id, locale)
);

CREATE TABLE messaging.message_reactions (
  message_id    uuid NOT NULL REFERENCES messaging.messages(id) ON DELETE CASCADE,
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  reaction      text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (message_id, account_id, reaction)
);

-- -----------------------------------------------------------------------------
-- 12. negotiation
-- -----------------------------------------------------------------------------
CREATE TABLE negotiation.negotiations (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id         uuid NOT NULL REFERENCES listing.listings(id),
  conversation_id    uuid NOT NULL REFERENCES messaging.conversations(id),
  buyer_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  seller_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  currency           char(3) NOT NULL REFERENCES geo.currencies(code),
  list_amount        bigint,                      -- listing price at open time (anchor)
  status             text NOT NULL DEFAULT 'open'
                     CHECK (status IN ('open','agreed','no_agreement','cancelled','expired','escalated_to_humans')),
  buyer_mode         text NOT NULL DEFAULT 'manual' CHECK (buyer_mode IN ('manual','assisted','agent')),
  seller_mode        text NOT NULL DEFAULT 'manual' CHECK (seller_mode IN ('manual','assisted','agent')),
  round              int NOT NULL DEFAULT 0,
  max_rounds         int NOT NULL DEFAULT 12,
  deadline_at        timestamptz,
  agreed_amount      bigint,
  agreed_offer_id    uuid,
  close_reason       text,                        -- 'agreement','no_zopa','max_rounds','deadline','withdrawn'
  opened_at          timestamptz NOT NULL DEFAULT now(),
  closed_at          timestamptz,
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CHECK (buyer_account_id <> seller_account_id)
);
-- Only one open negotiation per buyer per listing.
CREATE UNIQUE INDEX ux_negotiation_open ON negotiation.negotiations (listing_id, buyer_account_id)
  WHERE status = 'open';
CREATE INDEX ix_negotiation_seller ON negotiation.negotiations (seller_account_id, status);
SELECT core.add_touch_trigger('negotiation.negotiations');

-- Mandate = the private negotiation brief a user gives their agent.
-- Reservation price is ENCRYPTED at the application layer (NEGOTIATION_ENC_KEY) and is only
-- ever decrypted inside the NegotiationEngine. It is never sent to the LLM, never returned by
-- any API, never written to logs/events.
CREATE TABLE negotiation.mandates (
  id                    uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  negotiation_id        uuid NOT NULL REFERENCES negotiation.negotiations(id) ON DELETE CASCADE,
  account_id            uuid NOT NULL REFERENCES identity.accounts(id),
  side                  text NOT NULL CHECK (side IN ('buyer','seller')),
  granted_by_user_id    uuid NOT NULL REFERENCES identity.users(id),
  on_behalf_of_account_id uuid REFERENCES identity.accounts(id),  -- broker negotiating for owner
  reservation_amount_enc bytea NOT NULL,          -- buyer max / seller min (encrypted)
  opening_amount        bigint NOT NULL,          -- first offer the agent may make
  strategy              text NOT NULL DEFAULT 'balanced'
                        CHECK (strategy IN ('firm','balanced','flexible','custom')),
  concession_beta       numeric(5,3) NOT NULL DEFAULT 1.000,  -- <1 Boulware (firm), 1 linear, >1 Conceder
  min_step_amount       bigint NOT NULL DEFAULT 0,
  jitter_bps            int NOT NULL DEFAULT 150, -- ±1.5% noise on concessions (hides pattern)
  auto_accept           boolean NOT NULL DEFAULT false,  -- false => user approval needed to accept
  near_deal_gap_bps     int NOT NULL DEFAULT 300, -- escalate to humans when gap < 3%
  expires_at            timestamptz,
  status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','revoked','exhausted','completed')),
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (negotiation_id, side)
);
SELECT core.add_touch_trigger('negotiation.mandates');

CREATE TABLE negotiation.offers (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  negotiation_id     uuid NOT NULL REFERENCES negotiation.negotiations(id) ON DELETE CASCADE,
  round              int NOT NULL,
  from_side          text NOT NULL CHECK (from_side IN ('buyer','seller')),
  from_account_id    uuid NOT NULL REFERENCES identity.accounts(id),
  made_by            text NOT NULL CHECK (made_by IN ('human','agent')),
  amount             bigint NOT NULL CHECK (amount > 0),
  currency           char(3) NOT NULL,
  terms              jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {move_in:'2027-01-01', duration_months:12, includes:[...]}
  kind               text NOT NULL DEFAULT 'offer' CHECK (kind IN ('offer','counter_offer','final_offer')),
  status             text NOT NULL DEFAULT 'pending'
                     CHECK (status IN ('pending','accepted','rejected','countered','expired','withdrawn','awaiting_approval')),
  responds_to_offer_id uuid REFERENCES negotiation.offers(id),
  message_id         uuid REFERENCES messaging.messages(id),
  expires_at         timestamptz,
  decided_at         timestamptz,
  decided_by_user_id uuid REFERENCES identity.users(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (negotiation_id, round, from_side)
);
CREATE INDEX ix_offers_neg ON negotiation.offers (negotiation_id, round);

ALTER TABLE negotiation.negotiations
  ADD CONSTRAINT fk_neg_agreed_offer FOREIGN KEY (agreed_offer_id) REFERENCES negotiation.offers(id);

-- Negotiation Timeline (what users see). Never contains reservation prices.
CREATE TABLE negotiation.timeline (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  negotiation_id  uuid NOT NULL REFERENCES negotiation.negotiations(id) ON DELETE CASCADE,
  event           text NOT NULL,                 -- 'opened','party_joined','offer','counter_offer',
                                                 -- 'approval_requested','agreement','no_agreement','escalated'
  actor_side      text CHECK (actor_side IN ('buyer','seller','system')),
  actor_kind      text NOT NULL CHECK (actor_kind IN ('human','agent','system')),
  offer_id        uuid REFERENCES negotiation.offers(id),
  data            jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_timeline_neg ON negotiation.timeline (negotiation_id, created_at);

-- -----------------------------------------------------------------------------
-- 13. deal: Deal Room, agreements, Deal Record
-- -----------------------------------------------------------------------------
CREATE SEQUENCE deal.deal_code_seq START 100000;

CREATE TABLE deal.deals (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code               text NOT NULL UNIQUE DEFAULT ('VD-' || nextval('deal.deal_code_seq')::text),
  listing_id         uuid NOT NULL REFERENCES listing.listings(id),
  listing_snapshot   jsonb NOT NULL,             -- frozen title/attributes/price at deal time
  buyer_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  seller_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  broker_account_id  uuid REFERENCES identity.accounts(id),
  negotiation_id     uuid REFERENCES negotiation.negotiations(id),
  conversation_id    uuid REFERENCES messaging.conversations(id),  -- the Deal Room chat
  transaction_type   text NOT NULL REFERENCES catalog.transaction_types(key),
  workflow_key       text NOT NULL,
  workflow_version   int NOT NULL,
  state              text NOT NULL,              -- current state in the workflow definition
  agreed_amount      bigint,
  currency           char(3) REFERENCES geo.currencies(code),
  terms              jsonb NOT NULL DEFAULT '{}'::jsonb,
  outcome            text CHECK (outcome IN ('completed','cancelled','disputed','expired')),
  completed_at       timestamptz,
  cancelled_at       timestamptz,
  cancel_reason      text,
  cancelled_by_side  text CHECK (cancelled_by_side IN ('buyer','seller','broker','platform')),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (workflow_key, workflow_version) REFERENCES catalog.workflow_definitions (key, version)
);
CREATE INDEX ix_deals_buyer ON deal.deals (buyer_account_id, created_at DESC);
CREATE INDEX ix_deals_seller ON deal.deals (seller_account_id, created_at DESC);
CREATE INDEX ix_deals_listing ON deal.deals (listing_id);
SELECT core.add_touch_trigger('deal.deals');

CREATE TABLE deal.state_history (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  deal_id       uuid NOT NULL REFERENCES deal.deals(id) ON DELETE CASCADE,
  from_state    text,
  to_state      text NOT NULL,
  event         text NOT NULL,
  actor_account_id uuid,
  actor_kind    text NOT NULL CHECK (actor_kind IN ('user','agent','system','staff')),
  data          jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_deal_hist ON deal.state_history (deal_id, created_at);

CREATE TABLE deal.documents (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  deal_id       uuid NOT NULL REFERENCES deal.deals(id) ON DELETE CASCADE,
  asset_id      uuid NOT NULL REFERENCES media.assets(id),
  doc_type      text NOT NULL,                   -- 'id_copy','title_deed','registration','contract','receipt','other'
  uploaded_by_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  visible_to    text[] NOT NULL DEFAULT '{buyer,seller,broker}',
  created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE deal.agreements (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  deal_id         uuid NOT NULL REFERENCES deal.deals(id) ON DELETE CASCADE,
  version         int NOT NULL,
  template_key    text,                          -- 'al_long_term_rental_v1'
  locale          text NOT NULL REFERENCES i18n.languages(code),
  content         jsonb NOT NULL,                -- structured clauses
  rendered_asset_id uuid REFERENCES media.assets(id),  -- PDF
  content_hash    text NOT NULL,                 -- what gets signed
  status          text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','proposed','partially_signed','signed','superseded','void')),
  created_by_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (deal_id, version)
);

CREATE TABLE deal.agreement_signatures (
  agreement_id    uuid NOT NULL REFERENCES deal.agreements(id) ON DELETE CASCADE,
  account_id      uuid NOT NULL REFERENCES identity.accounts(id),
  signed_by_user_id uuid NOT NULL REFERENCES identity.users(id),
  method          text NOT NULL CHECK (method IN ('click_accept','otp_confirmed','qualified_esign')),
  content_hash    text NOT NULL,
  ip_hash         text,
  signed_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (agreement_id, account_id)
);

CREATE TABLE deal.disputes (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  deal_id         uuid NOT NULL REFERENCES deal.deals(id),
  opened_by_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  reason          text NOT NULL,
  details         text,
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_review','resolved','rejected')),
  resolution      text,
  assigned_to     uuid REFERENCES identity.users(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  resolved_at     timestamptz
);

-- -----------------------------------------------------------------------------
-- 14. payment: provider-agnostic payments, double-entry ledger, commissions, plans
-- -----------------------------------------------------------------------------
CREATE TABLE payment.payments (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  purpose           text NOT NULL CHECK (purpose IN
                      ('promotion','subscription','booking','reservation_deposit','commission','service','ad_campaign')),
  ref_type          text NOT NULL,               -- 'promotion','booking','reservation','subscription','deal'
  ref_id            uuid NOT NULL,
  payer_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  payee_account_id  uuid REFERENCES identity.accounts(id),     -- NULL = VENDII
  amount            bigint NOT NULL CHECK (amount > 0),
  currency          char(3) NOT NULL REFERENCES geo.currencies(code),
  tax_amount        bigint NOT NULL DEFAULT 0,
  provider          text NOT NULL,               -- 'paysera','2checkout','stripe_connect','manual'
  provider_ref      text,
  status            text NOT NULL DEFAULT 'created'
                    CHECK (status IN ('created','pending','authorized','captured','failed','cancelled',
                                      'refunded','partially_refunded')),
  idempotency_key   text UNIQUE,
  metadata          jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_payments_ref ON payment.payments (ref_type, ref_id);
CREATE INDEX ix_payments_payer ON payment.payments (payer_account_id, created_at DESC);
SELECT core.add_touch_trigger('payment.payments');

CREATE TABLE payment.provider_events (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  provider        text NOT NULL,
  provider_event_id text NOT NULL,
  payload         jsonb NOT NULL,
  processed_at    timestamptz,
  received_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (provider, provider_event_id)
);

CREATE TABLE payment.refunds (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  payment_id    uuid NOT NULL REFERENCES payment.payments(id),
  amount        bigint NOT NULL CHECK (amount > 0),
  reason        text,
  status        text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','succeeded','failed')),
  provider_ref  text,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- Double-entry ledger: every money movement = balanced entries. Foundation for automated accounting.
CREATE TABLE payment.ledger_accounts (
  code          text PRIMARY KEY,                -- 'revenue:promotions', 'liability:deposits_held',
                                                 -- 'expense:ai_openqcore', 'asset:paysera', 'tax:vat_payable'
  name          text NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('asset','liability','revenue','expense','equity'))
);

CREATE TABLE payment.ledger_entries (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  journal_id    uuid NOT NULL,                   -- groups the balanced lines of one transaction
  account_code  text NOT NULL REFERENCES payment.ledger_accounts(code),
  direction     text NOT NULL CHECK (direction IN ('debit','credit')),
  amount        bigint NOT NULL CHECK (amount > 0),
  currency      char(3) NOT NULL,
  payment_id    uuid REFERENCES payment.payments(id),
  description   text,
  occurred_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_ledger_journal ON payment.ledger_entries (journal_id);
CREATE INDEX ix_ledger_account ON payment.ledger_entries (account_code, occurred_at);

CREATE TABLE payment.commission_rules (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  country_code     char(2) REFERENCES geo.countries(code),
  sector_key       text REFERENCES catalog.sectors(key),
  transaction_type text REFERENCES catalog.transaction_types(key),
  rate_bps         int NOT NULL DEFAULT 0,       -- 250 = 2.5%
  fixed_amount     bigint NOT NULL DEFAULT 0,
  min_amount       bigint,
  max_amount       bigint,
  currency         char(3) NOT NULL REFERENCES geo.currencies(code),
  payer            text NOT NULL CHECK (payer IN ('buyer','seller','split')),
  active_from      timestamptz NOT NULL DEFAULT now(),
  active_to        timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE payment.plans (
  key            text PRIMARY KEY,               -- 'business_basic','agency_pro','dealer_pro'
  name_i18n      jsonb NOT NULL,
  audience       text NOT NULL CHECK (audience IN ('individual','organization','broker')),
  price_amount   bigint NOT NULL,
  currency       char(3) NOT NULL REFERENCES geo.currencies(code),
  interval       text NOT NULL CHECK (interval IN ('month','year')),
  entitlements   jsonb NOT NULL,                 -- {max_active_listings:200, free_boosts:10, ai_quota:...}
  is_active      boolean NOT NULL DEFAULT true
);

CREATE TABLE payment.subscriptions (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid NOT NULL REFERENCES identity.accounts(id),
  plan_key        text NOT NULL REFERENCES payment.plans(key),
  status          text NOT NULL CHECK (status IN ('trialing','active','past_due','cancelled','expired')),
  current_period_start timestamptz NOT NULL,
  current_period_end   timestamptz NOT NULL,
  cancel_at_period_end boolean NOT NULL DEFAULT false,
  provider        text,
  provider_ref    text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_sub_active ON payment.subscriptions (account_id) WHERE status IN ('trialing','active','past_due');
SELECT core.add_touch_trigger('payment.subscriptions');

-- -----------------------------------------------------------------------------
-- 15. booking: reservations (real estate) + short-term stays with no double booking
-- -----------------------------------------------------------------------------
CREATE TABLE booking.calendars (
  listing_id        uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  timezone          text NOT NULL,
  check_in_time     time NOT NULL DEFAULT '14:00',
  check_out_time    time NOT NULL DEFAULT '11:00',
  min_nights        smallint NOT NULL DEFAULT 1,
  max_nights        smallint,
  advance_notice_hours smallint NOT NULL DEFAULT 24,
  instant_book      boolean NOT NULL DEFAULT false,
  ical_import_urls  text[] NOT NULL DEFAULT '{}',  -- sync with Airbnb/Booking calendars
  ical_export_token text UNIQUE,
  updated_at        timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE booking.rate_rules (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  period        daterange NOT NULL,
  nightly_amount bigint NOT NULL,
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  weekly_discount_bps  int NOT NULL DEFAULT 0,
  monthly_discount_bps int NOT NULL DEFAULT 0,
  min_nights    smallint,
  priority      int NOT NULL DEFAULT 0
);
CREATE INDEX ix_rate_rules ON booking.rate_rules USING gist (listing_id, period);

CREATE TABLE booking.bookings (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code              text NOT NULL UNIQUE,
  listing_id        uuid NOT NULL REFERENCES listing.listings(id),
  guest_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  host_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  stay              daterange NOT NULL,          -- [check_in, check_out)
  guests            smallint NOT NULL DEFAULT 1,
  status            text NOT NULL DEFAULT 'requested'
                    CHECK (status IN ('requested','awaiting_payment','confirmed','declined','cancelled',
                                      'checked_in','completed','no_show')),
  price_breakdown   jsonb NOT NULL,              -- nights, nightly, fees, discounts, taxes
  total_amount      bigint NOT NULL,
  currency          char(3) NOT NULL REFERENCES geo.currencies(code),
  payment_id        uuid REFERENCES payment.payments(id),
  deal_id           uuid REFERENCES deal.deals(id),
  hold_expires_at   timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_bookings_listing ON booking.bookings (listing_id, stay);
CREATE INDEX ix_bookings_guest ON booking.bookings (guest_account_id, created_at DESC);
SELECT core.add_touch_trigger('booking.bookings');

-- The double-booking guarantee lives in the DATABASE, not in app code:
-- no two active blocks on the same listing may overlap.
CREATE TABLE booking.calendar_blocks (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  period        daterange NOT NULL,
  kind          text NOT NULL CHECK (kind IN ('booking_hold','booking','owner_block','maintenance','external_ical')),
  booking_id    uuid REFERENCES booking.bookings(id) ON DELETE CASCADE,
  is_active     boolean NOT NULL DEFAULT true,
  expires_at    timestamptz,                     -- holds expire if payment is not completed
  created_at    timestamptz NOT NULL DEFAULT now(),
  EXCLUDE USING gist (listing_id WITH =, period WITH &&) WHERE (is_active)
);

-- Real-estate reservation (sale or long-term rent): request -> accepted -> deposit -> deal.
CREATE TABLE booking.reservations (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id         uuid NOT NULL REFERENCES listing.listings(id),
  requester_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  owner_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  status             text NOT NULL DEFAULT 'requested'
                     CHECK (status IN ('requested','accepted','declined','deposit_pending','held',
                                       'expired','cancelled','converted')),
  deposit_amount     bigint,
  currency           char(3) REFERENCES geo.currencies(code),
  payment_id         uuid REFERENCES payment.payments(id),
  hold_until         timestamptz,
  deal_id            uuid REFERENCES deal.deals(id),
  terms              jsonb NOT NULL DEFAULT '{}'::jsonb,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
-- Only one active hold per listing.
CREATE UNIQUE INDEX ux_reservation_active ON booking.reservations (listing_id)
  WHERE status IN ('deposit_pending','held');
SELECT core.add_touch_trigger('booking.reservations');

-- -----------------------------------------------------------------------------
-- 16. scheduling: appointments (viewing, test drive, inspection, meeting)
-- -----------------------------------------------------------------------------
CREATE TABLE scheduling.availability (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  listing_id    uuid REFERENCES listing.listings(id) ON DELETE CASCADE,   -- NULL = general availability
  weekday       smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),
  start_time    time NOT NULL,
  end_time      time NOT NULL,
  timezone      text NOT NULL,
  CHECK (end_time > start_time)
);

CREATE TABLE scheduling.appointments (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  kind              text NOT NULL CHECK (kind IN ('viewing','virtual_viewing','test_drive','inspection','meeting','handover')),
  listing_id        uuid REFERENCES listing.listings(id),
  conversation_id   uuid REFERENCES messaging.conversations(id),
  deal_id           uuid REFERENCES deal.deals(id),
  organizer_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  time_range        tstzrange NOT NULL,
  timezone          text NOT NULL,
  location          jsonb NOT NULL DEFAULT '{}'::jsonb,  -- address / meeting link
  status            text NOT NULL DEFAULT 'proposed'
                    CHECK (status IN ('proposed','confirmed','rescheduled','cancelled','completed','no_show')),
  proposed_by       text NOT NULL DEFAULT 'human' CHECK (proposed_by IN ('human','agent')),
  notes             text,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_appt_listing ON scheduling.appointments USING gist (listing_id, time_range);
SELECT core.add_touch_trigger('scheduling.appointments');

CREATE TABLE scheduling.appointment_participants (
  appointment_id uuid NOT NULL REFERENCES scheduling.appointments(id) ON DELETE CASCADE,
  account_id     uuid NOT NULL REFERENCES identity.accounts(id),
  response       text NOT NULL DEFAULT 'pending' CHECK (response IN ('pending','accepted','declined')),
  attended       boolean,
  PRIMARY KEY (appointment_id, account_id)
);

-- -----------------------------------------------------------------------------
-- 17. trust: signals, scores, risk, reports, moderation, duplicates, trust graph
-- -----------------------------------------------------------------------------

-- Raw signals. Every score is explainable from these rows.
CREATE TABLE trust.signals (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  subject_type  text NOT NULL CHECK (subject_type IN ('account','user','listing','device','contact','message')),
  subject_id    uuid NOT NULL,
  signal_key    text NOT NULL,                   -- 'phone_verified','deal_completed','report_received',
                                                 -- 'price_anomaly','shared_device','off_platform_payment_request'
  value         numeric NOT NULL DEFAULT 1,
  weight        numeric NOT NULL DEFAULT 1,
  polarity      text NOT NULL CHECK (polarity IN ('positive','negative','neutral')),
  source        text NOT NULL,                   -- 'system','ai','user_report','staff'
  evidence      jsonb NOT NULL DEFAULT '{}'::jsonb,
  occurred_at   timestamptz NOT NULL DEFAULT now(),
  expires_at    timestamptz
);
CREATE INDEX ix_signals_subject ON trust.signals (subject_type, subject_id, occurred_at DESC);
CREATE INDEX ix_signals_key ON trust.signals (signal_key, occurred_at DESC);

CREATE TABLE trust.scores (
  account_id      uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  score           smallint NOT NULL CHECK (score BETWEEN 0 AND 100),
  components      jsonb NOT NULL,                -- {verification:25, history:30, responsiveness:18, ...}
  model_version   text NOT NULL,
  response_rate   numeric(5,2),
  median_response_minutes int,
  completed_deals int NOT NULL DEFAULT 0,
  cancellation_rate numeric(5,2),
  dispute_rate    numeric(5,2),
  computed_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE trust.risk_assessments (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  subject_type  text NOT NULL,
  subject_id    uuid NOT NULL,
  level         text NOT NULL CHECK (level IN ('low','medium','high')),
  score         smallint NOT NULL CHECK (score BETWEEN 0 AND 100),
  reasons       jsonb NOT NULL,                  -- [{signal_key, contribution, evidence}]
  action        text NOT NULL DEFAULT 'none'
                CHECK (action IN ('none','require_verification','hold_for_review','limit_features','suspend')),
  model_version text NOT NULL,
  reviewed_by   uuid REFERENCES identity.users(id),
  review_decision text CHECK (review_decision IN ('confirmed','overturned')),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_risk_subject ON trust.risk_assessments (subject_type, subject_id, created_at DESC);

CREATE TABLE trust.reports (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  reporter_account_id uuid REFERENCES identity.accounts(id),
  subject_type       text NOT NULL CHECK (subject_type IN ('listing','account','message','review')),
  subject_id         uuid NOT NULL,
  reason             text NOT NULL,              -- 'scam','duplicate','wrong_info','already_sold','offensive','other'
  details            text,
  status             text NOT NULL DEFAULT 'open' CHECK (status IN ('open','in_review','actioned','dismissed')),
  case_id            uuid,
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_reports_subject ON trust.reports (subject_type, subject_id);

CREATE TABLE trust.moderation_cases (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  queue         text NOT NULL,                   -- 'listing_review','duplicates','fraud','verification','ads'
  subject_type  text NOT NULL,
  subject_id    uuid NOT NULL,
  priority      smallint NOT NULL DEFAULT 3,
  status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open','assigned','resolved')),
  assigned_to   uuid REFERENCES identity.users(id),
  decision      text,
  decision_notes text,
  ai_recommendation jsonb,
  created_at    timestamptz NOT NULL DEFAULT now(),
  resolved_at   timestamptz
);
CREATE INDEX ix_mod_queue ON trust.moderation_cases (queue, status, priority, created_at);

ALTER TABLE trust.reports ADD CONSTRAINT fk_reports_case FOREIGN KEY (case_id) REFERENCES trust.moderation_cases(id);

-- Duplicate candidates between two listings, with per-component evidence.
CREATE TABLE trust.duplicate_candidates (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_a_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  listing_b_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  probability     smallint NOT NULL CHECK (probability BETWEEN 0 AND 100),
  components      jsonb NOT NULL,                -- {image:0.97, text:0.81, geo_m:12, attrs:0.9, contact:true}
  same_owner      boolean NOT NULL,
  status          text NOT NULL DEFAULT 'open' CHECK (status IN ('open','confirmed','dismissed','merged')),
  decided_by      uuid REFERENCES identity.users(id),
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (listing_a_id < listing_b_id),
  UNIQUE (listing_a_id, listing_b_id)
);
CREATE INDEX ix_dup_b ON trust.duplicate_candidates (listing_b_id);

-- Trust Graph: edges between entities (all identifiers hashed with TRUST_HMAC_KEY).
-- node types: account, user, device, phone_hash, email_hash, ip_hash, listing, payment_instrument_hash
CREATE TABLE trust.graph_edges (
  from_type     text NOT NULL,
  from_id       text NOT NULL,
  to_type       text NOT NULL,
  to_id         text NOT NULL,
  relation      text NOT NULL,                   -- 'uses_device','has_phone','posted','paid_with','same_images_as'
  weight        numeric NOT NULL DEFAULT 1,
  first_seen_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at  timestamptz NOT NULL DEFAULT now(),
  count         int NOT NULL DEFAULT 1,
  PRIMARY KEY (from_type, from_id, to_type, to_id, relation)
);
CREATE INDEX ix_graph_to ON trust.graph_edges (to_type, to_id);

-- -----------------------------------------------------------------------------
-- 18. reputation
-- -----------------------------------------------------------------------------
CREATE TABLE reputation.dimensions (
  role          text NOT NULL CHECK (role IN ('seller','buyer','broker','host','guest','provider')),
  key           text NOT NULL,                   -- 'communication','honesty','accuracy','reliability',...
  label_i18n    jsonb NOT NULL,
  sort_order    int NOT NULL DEFAULT 0,
  PRIMARY KEY (role, key)
);

-- Reviews only after a real interaction (deal/booking/appointment) — no anonymous drive-by reviews.
CREATE TABLE reputation.reviews (
  id                  uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  deal_id             uuid REFERENCES deal.deals(id),
  booking_id          uuid REFERENCES booking.bookings(id),
  appointment_id      uuid REFERENCES scheduling.appointments(id),
  reviewer_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  subject_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  subject_role        text NOT NULL CHECK (subject_role IN ('seller','buyer','broker','host','guest','provider')),
  overall             smallint NOT NULL CHECK (overall BETWEEN 1 AND 5),
  dimensions          jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"communication":5,"accuracy":4}
  body                text,
  body_locale         text REFERENCES i18n.languages(code),
  status              text NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending','published','hidden','removed')),
  publish_after       timestamptz,               -- double-blind: publish when both reviewed or window ends
  reply_body          text,
  replied_at          timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now(),
  CHECK (num_nonnulls(deal_id, booking_id, appointment_id) = 1),
  CHECK (reviewer_account_id <> subject_account_id)
);
CREATE UNIQUE INDEX ux_review_once ON reputation.reviews
  (coalesce(deal_id, booking_id, appointment_id), reviewer_account_id, subject_role);
CREATE INDEX ix_reviews_subject ON reputation.reviews (subject_account_id, subject_role, status);

CREATE TABLE reputation.summaries (
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  role          text NOT NULL,
  review_count  int NOT NULL DEFAULT 0,
  avg_overall   numeric(3,2),
  dimensions    jsonb NOT NULL DEFAULT '{}'::jsonb,  -- per-dimension averages
  reputation_score smallint CHECK (reputation_score BETWEEN 0 AND 100), -- reviews + behaviour (e.g. Broker Reputation Score)
  updated_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, role)
);

-- -----------------------------------------------------------------------------
-- 19. ai: usage, agent profile, explicit preferences, tasks/actions, insights
-- -----------------------------------------------------------------------------
CREATE TABLE ai.usage (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid REFERENCES identity.accounts(id),
  user_id         uuid REFERENCES identity.users(id),
  task_key        text NOT NULL,                 -- 'parse_search_query','draft_listing','translate_message',...
  model_key       text NOT NULL,
  prompt_version  text,
  input_tokens    int NOT NULL DEFAULT 0,
  output_tokens   int NOT NULL DEFAULT 0,
  cost_micros     bigint NOT NULL DEFAULT 0,     -- cost charged by OpenQCore, in micro-EUR
  latency_ms      int,
  status          text NOT NULL CHECK (status IN ('ok','error','timeout','fallback','cached')),
  error_code      text,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_ai_usage_acc ON ai.usage (account_id, created_at DESC);
CREATE INDEX ix_ai_usage_task ON ai.usage (task_key, created_at DESC);

CREATE TABLE ai.agent_profiles (
  account_id        uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  enabled           boolean NOT NULL DEFAULT true,
  language          text REFERENCES i18n.languages(code),
  autonomy          text NOT NULL DEFAULT 'assist'
                    CHECK (autonomy IN ('assist','act_with_approval','act_within_limits')),
  tone              text NOT NULL DEFAULT 'polite' CHECK (tone IN ('polite','direct','friendly','formal')),
  daily_action_cap  int NOT NULL DEFAULT 50,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('ai.agent_profiles');

-- User preferences the agent uses. Visible and deletable by the user ("What VENDII knows about me").
CREATE TABLE ai.preferences (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  scope         text NOT NULL DEFAULT 'global',  -- 'global' or a sector key
  key           text NOT NULL,                   -- 'budget_max','preferred_locations','exclude_ground_floor'
  value         jsonb NOT NULL,
  source        text NOT NULL CHECK (source IN ('explicit','confirmed_inference')),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (account_id, scope, key)
);

CREATE TABLE ai.agent_tasks (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id      uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  kind            text NOT NULL CHECK (kind IN
                    ('search','compare','ask_seller','negotiate','schedule','watch','summarize','prepare_agreement')),
  instruction     text,                          -- what the user said
  params          jsonb NOT NULL DEFAULT '{}'::jsonb,
  status          text NOT NULL DEFAULT 'running'
                  CHECK (status IN ('running','waiting_approval','waiting_counterparty','done','failed','cancelled')),
  result          jsonb,
  related_type    text,                          -- 'listing','negotiation','conversation','deal'
  related_id      uuid,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_agent_tasks_acc ON ai.agent_tasks (account_id, status);
SELECT core.add_touch_trigger('ai.agent_tasks');

-- Every outward action the agent takes or proposes. High-risk actions require approval.
CREATE TABLE ai.agent_actions (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  task_id         uuid NOT NULL REFERENCES ai.agent_tasks(id) ON DELETE CASCADE,
  action_type     text NOT NULL,                 -- 'send_message','make_offer','accept_offer','book_appointment'
  risk            text NOT NULL CHECK (risk IN ('low','medium','high')),
  payload         jsonb NOT NULL,
  status          text NOT NULL DEFAULT 'proposed'
                  CHECK (status IN ('proposed','approved','rejected','executed','failed','blocked_by_policy')),
  approved_by_user_id uuid REFERENCES identity.users(id),
  approved_at     timestamptz,
  executed_at     timestamptz,
  policy_check    jsonb,                         -- which rule allowed/blocked it
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_agent_actions_task ON ai.agent_actions (task_id);

-- AI-derived insights about a listing (price estimate, quality breakdown, image findings).
CREATE TABLE ai.listing_insights (
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  kind          text NOT NULL CHECK (kind IN ('price_estimate','quality','image_review','attribute_suggestions','moderation')),
  payload       jsonb NOT NULL,                  -- price_estimate: {low, high, currency, per_m2, comparables:[ids], confidence}
  model_key     text NOT NULL,
  source_hash   text NOT NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (listing_id, kind)
);

CREATE TABLE ai.prompt_templates (
  key           text NOT NULL,
  version       int NOT NULL,
  template      text NOT NULL,
  output_schema jsonb,
  model_key     text NOT NULL,
  is_active     boolean NOT NULL DEFAULT false,
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (key, version)
);

-- -----------------------------------------------------------------------------
-- 20. notify
-- -----------------------------------------------------------------------------
CREATE TABLE notify.notifications (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  user_id       uuid REFERENCES identity.users(id),   -- specific org member, or NULL = all
  kind          text NOT NULL,                   -- 'new_message','offer_received','price_drop','deal_update',...
  title_key     text NOT NULL,                   -- i18n key, rendered in recipient's locale
  params        jsonb NOT NULL DEFAULT '{}'::jsonb,
  link          text,
  channels_sent text[] NOT NULL DEFAULT '{}',    -- 'in_app','push','email','sms','whatsapp'
  read_at       timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_notif_acc ON notify.notifications (account_id, created_at DESC);
CREATE INDEX ix_notif_unread ON notify.notifications (account_id) WHERE read_at IS NULL;

CREATE TABLE notify.preferences (
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  kind          text NOT NULL,
  channels      text[] NOT NULL,
  quiet_hours   jsonb,
  PRIMARY KEY (user_id, kind)
);

CREATE TABLE notify.push_tokens (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  platform      text NOT NULL CHECK (platform IN ('ios','android','web')),
  token         text NOT NULL UNIQUE,
  last_used_at  timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now()
);

-- -----------------------------------------------------------------------------
-- 21. ads: Phase 1 = listing promotions; Phase 3 = self-serve campaigns
-- -----------------------------------------------------------------------------
CREATE TABLE ads.packages (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  key           text NOT NULL UNIQUE,            -- 'boost_7d','featured_30d','premium_7d','spotlight_24h'
  level         smallint NOT NULL CHECK (level BETWEEN 1 AND 5),  -- 1 Standard .. 5 Elite/Spotlight
  name_i18n     jsonb NOT NULL,
  duration_hours int NOT NULL,
  benefits      text[] NOT NULL,                 -- 'priority_rank','badge','highlight','homepage_eligible'
  is_active     boolean NOT NULL DEFAULT true
);

-- Price matrix: package x country x sector x category (most specific match wins).
CREATE TABLE ads.package_prices (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  package_id    uuid NOT NULL REFERENCES ads.packages(id) ON DELETE CASCADE,
  country_code  char(2) REFERENCES geo.countries(code),
  sector_key    text REFERENCES catalog.sectors(key),
  category_id   uuid REFERENCES catalog.categories(id),
  location_id   uuid REFERENCES geo.locations(id),
  amount        bigint NOT NULL,
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  active_from   timestamptz NOT NULL DEFAULT now(),
  active_to     timestamptz
);

CREATE TABLE ads.promotions (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  account_id    uuid NOT NULL REFERENCES identity.accounts(id),
  package_id    uuid NOT NULL REFERENCES ads.packages(id),
  level         smallint NOT NULL,
  period        tstzrange NOT NULL,
  status        text NOT NULL DEFAULT 'pending_payment'
                CHECK (status IN ('pending_payment','scheduled','active','ended','cancelled','refunded')),
  payment_id    uuid REFERENCES payment.payments(id),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_promotions_active ON ads.promotions USING gist (listing_id, period);

-- Placement inventory (Owner Dashboard): slots on pages.
CREATE TABLE ads.placements (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  key           text NOT NULL UNIQUE,            -- 'home.featured', 'home.banner_1', 're.search.inline_1'
  page          text NOT NULL CHECK (page IN ('home','category','subcategory','search','listing_detail','content')),
  sector_key    text REFERENCES catalog.sectors(key),
  format        text NOT NULL CHECK (format IN ('listing_card','banner_wide','banner_square','native_card')),
  sizes         jsonb NOT NULL,                  -- {desktop:{w,h}, tablet:{w,h}, mobile:{w,h}}
  max_items     smallint NOT NULL DEFAULT 1,
  frequency_cap_per_day smallint NOT NULL DEFAULT 3,
  is_active     boolean NOT NULL DEFAULT true
);

-- Phase 3 tables (campaigns). Created now so promotions/analytics share one model.
CREATE TABLE ads.campaigns (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  advertiser_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  name            text NOT NULL,
  objective       text NOT NULL CHECK (objective IN ('awareness','traffic','leads','messages')),
  status          text NOT NULL DEFAULT 'draft'
                  CHECK (status IN ('draft','in_review','approved','rejected','active','paused','ended')),
  targeting       jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {countries, locations, sectors, categories, audiences, locales, contexts}
  budget_amount   bigint,
  currency        char(3) REFERENCES geo.currencies(code),
  period          tstzrange,
  review          jsonb,                         -- AI quality/brand-safety review + manual decision
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('ads.campaigns');

CREATE TABLE ads.creatives (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  campaign_id   uuid NOT NULL REFERENCES ads.campaigns(id) ON DELETE CASCADE,
  variant       text NOT NULL DEFAULT 'A',
  format        text NOT NULL,
  locale        text NOT NULL REFERENCES i18n.languages(code),
  headline      text,
  body          text,
  cta           text,
  asset_id      uuid REFERENCES media.assets(id),
  target_url    text,
  quality_score smallint,
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','rejected'))
);

CREATE TABLE ads.campaign_placements (
  campaign_id   uuid NOT NULL REFERENCES ads.campaigns(id) ON DELETE CASCADE,
  placement_id  uuid NOT NULL REFERENCES ads.placements(id),
  bid_amount    bigint,
  PRIMARY KEY (campaign_id, placement_id)
);

-- Aggregated delivery stats (raw impressions go to an analytics store, not Postgres).
CREATE TABLE ads.delivery_daily (
  day           date NOT NULL,
  campaign_id   uuid REFERENCES ads.campaigns(id) ON DELETE CASCADE,
  promotion_id  uuid REFERENCES ads.promotions(id) ON DELETE CASCADE,
  creative_id   uuid REFERENCES ads.creatives(id) ON DELETE CASCADE,
  placement_id  uuid REFERENCES ads.placements(id),
  impressions   bigint NOT NULL DEFAULT 0,
  clicks        bigint NOT NULL DEFAULT 0,
  leads         int NOT NULL DEFAULT 0,
  spend         bigint NOT NULL DEFAULT 0,
  CHECK (num_nonnulls(campaign_id, promotion_id) = 1)
);
CREATE UNIQUE INDEX ux_delivery_daily ON ads.delivery_daily
  (day, coalesce(campaign_id, promotion_id), coalesce(creative_id, '00000000-0000-0000-0000-000000000000'::uuid),
   coalesce(placement_id, '00000000-0000-0000-0000-000000000000'::uuid));

-- -----------------------------------------------------------------------------
-- 22. admin: staff, settings, flags, homepage
-- -----------------------------------------------------------------------------
CREATE TABLE admin.staff_roles (
  key           text PRIMARY KEY,                -- 'owner','admin','moderator','support','finance','content'
  name          text NOT NULL,
  permissions   text[] NOT NULL                  -- 'catalog.write','trust.review','finance.read',...
);

CREATE TABLE admin.staff_members (
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  role_key      text NOT NULL REFERENCES admin.staff_roles(key),
  country_scope char(2)[],                       -- NULL = all countries
  granted_by    uuid REFERENCES identity.users(id),
  granted_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, role_key)
);

CREATE TABLE admin.settings (
  key           text PRIMARY KEY,                -- 'listing.default_expiry_days', 'trust.auto_hold_threshold'
  value         jsonb NOT NULL,
  description   text,
  updated_by    uuid REFERENCES identity.users(id),
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE admin.feature_flags (
  key           text PRIMARY KEY,                -- 'agent_negotiation', 'short_term_booking'
  enabled       boolean NOT NULL DEFAULT false,
  rules         jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {countries:[...], account_ids:[...], percent:10}
  updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE admin.homepage_sections (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  key           text NOT NULL,                   -- 'hero','featured','recommended','categories','popular_locations'
  kind          text NOT NULL CHECK (kind IN ('hero','listing_rail','category_grid','location_grid',
                                              'banner_slot','search_suggestions','ai_recommendations')),
  config        jsonb NOT NULL DEFAULT '{}'::jsonb,  -- {source:'featured', sector:'real_estate', limit:12, placement_key:...}
  country_code  char(2) REFERENCES geo.countries(code),
  locale        text REFERENCES i18n.languages(code),
  audience      text,                            -- NULL = everyone
  sort_order    int NOT NULL DEFAULT 0,
  visible_from  timestamptz,
  visible_to    timestamptz,
  is_active     boolean NOT NULL DEFAULT true,
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_homepage ON admin.homepage_sections (country_code, is_active, sort_order);
