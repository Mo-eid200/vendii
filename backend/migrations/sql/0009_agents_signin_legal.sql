-- 0009: negotiation agents that work for you (standing seller agents, buyer hunts, two-sided confirmation),
--       dark theme by default, and a record of which terms each user accepted.

-- -----------------------------------------------------------------------------------------------------------
-- Seller agent on a listing: answers every incoming offer within the seller's sealed floor.
-- -----------------------------------------------------------------------------------------------------------
CREATE TABLE negotiation.listing_agents (
  listing_id             uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  account_id             uuid NOT NULL REFERENCES identity.accounts(id),
  granted_by_user_id     uuid NOT NULL REFERENCES identity.users(id),
  reservation_amount_enc bytea NOT NULL,                 -- lowest price the seller accepts (sealed)
  strategy               text NOT NULL DEFAULT 'balanced' CHECK (strategy IN ('firm','balanced','flexible')),
  min_step_amount        bigint NOT NULL DEFAULT 0 CHECK (min_step_amount >= 0),
  status                 text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused')),
  negotiations_started   int NOT NULL DEFAULT 0,
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('negotiation.listing_agents');

-- -----------------------------------------------------------------------------------------------------------
-- Buyer hunt: a saved search plus a sealed budget. When a matching listing appears, the agent opens a
-- negotiation on the buyer's behalf, starting below the asking price.
-- -----------------------------------------------------------------------------------------------------------
CREATE TABLE negotiation.hunts (
  id                     uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id             uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  user_id                uuid NOT NULL REFERENCES identity.users(id),
  saved_search_id        uuid NOT NULL REFERENCES search.saved_searches(id) ON DELETE CASCADE,
  currency               char(3) NOT NULL REFERENCES geo.currencies(code),
  max_amount_enc         bytea NOT NULL,                 -- most the buyer pays (sealed)
  opening_discount_bps   int NOT NULL DEFAULT 1200 CHECK (opening_discount_bps BETWEEN 0 AND 5000),
  strategy               text NOT NULL DEFAULT 'balanced' CHECK (strategy IN ('firm','balanced','flexible')),
  max_open               int NOT NULL DEFAULT 3 CHECK (max_open BETWEEN 1 AND 10),
  status                 text NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','ended')),
  negotiations_started   int NOT NULL DEFAULT 0,
  created_at             timestamptz NOT NULL DEFAULT now(),
  updated_at             timestamptz NOT NULL DEFAULT now(),
  UNIQUE (saved_search_id)
);
CREATE INDEX ix_hunts_active ON negotiation.hunts (saved_search_id) WHERE status = 'active';
SELECT core.add_touch_trigger('negotiation.hunts');

ALTER TABLE negotiation.negotiations
  ADD COLUMN hunt_id             uuid REFERENCES negotiation.hunts(id) ON DELETE SET NULL,
  ADD COLUMN pending_offer_id    uuid REFERENCES negotiation.offers(id),
  ADD COLUMN buyer_confirmed_at  timestamptz,
  ADD COLUMN seller_confirmed_at timestamptz;

-- -----------------------------------------------------------------------------------------------------------
-- Terms acceptance (which version, when) — part of the legal record.
-- -----------------------------------------------------------------------------------------------------------
ALTER TABLE identity.users
  ADD COLUMN terms_version     text,
  ADD COLUMN terms_accepted_at timestamptz;

-- -----------------------------------------------------------------------------------------------------------
-- Settings
-- -----------------------------------------------------------------------------------------------------------
UPDATE admin.settings SET value = '"graphite"',
       description = 'Default colour theme: graphite, dusk, midnight (dark) · daylight, mist (light) · system'
 WHERE key = 'site.default_theme' AND value IN ('"system"', '"midnight"');
INSERT INTO admin.settings (key, value, description) VALUES
  ('site.default_theme', '"graphite"', 'Default colour theme: graphite, dusk, midnight (dark) · daylight, mist (light) · system'),
  ('legal.terms_version', '"2026-12"', 'Version of the Terms and Privacy Policy new users accept'),
  ('legal.updated_at', '"2026-12-04"', 'Date shown as "last updated" on the Terms and Privacy pages'),
  ('legal.company_name', '"OpenQCore Albania"', 'Legal name of the company that runs VENDII (shown in Terms and Privacy)'),
  ('legal.company_nipt', '""', 'Company tax number (NIPT) shown in Terms and Privacy'),
  ('legal.company_address', '"Tirana, Albania"', 'Registered address shown in Terms and Privacy'),
  ('legal.privacy_email', '"privacy@vendii.com"', 'Where people send privacy and data requests'),
  ('negotiation.hunt_max_open', '3', 'How many negotiations one buyer hunt may run at the same time'),
  ('negotiation.confirm_hours', '48', 'Hours both sides have to confirm an agreement their agents reached')
ON CONFLICT (key) DO NOTHING;
