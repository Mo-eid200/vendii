-- =============================================================================
-- VENDII — 0006 Multi-country launch, trust, imports, staff MFA
-- =============================================================================

-- --- Countries: launch lifecycle, domain, tax, phone trunk prefix --------------------------------
ALTER TABLE geo.countries
  ADD COLUMN launch_status text NOT NULL DEFAULT 'draft'
      CHECK (launch_status IN ('draft','ready','live','paused')),
  ADD COLUMN domain text UNIQUE,                       -- vendii.al, vendii.xk … (NULL = path only: /al/…)
  ADD COLUMN vat_rate_bps int NOT NULL DEFAULT 0 CHECK (vat_rate_bps BETWEEN 0 AND 5000),
  ADD COLUMN trunk_prefix text NOT NULL DEFAULT '0',   -- national leading digit dropped in E.164
  ADD COLUMN whatsapp_locale text;                     -- language code of the OTP template (e.g. sq, en_US)
UPDATE geo.countries SET launch_status = 'live', domain = 'vendii.al', vat_rate_bps = 2000,
       whatsapp_locale = 'sq' WHERE code = 'AL';

-- Regional languages and currencies ready for the next markets (inactive until launched).
INSERT INTO i18n.languages (code, name_native, name_en, direction, is_active, sort_order) VALUES
  ('el', 'Ελληνικά', 'Greek', 'ltr', false, 7),
  ('mk', 'Македонски', 'Macedonian', 'ltr', false, 8),
  ('sr', 'Srpski', 'Serbian', 'ltr', false, 9)
ON CONFLICT (code) DO NOTHING;
INSERT INTO geo.currencies (code, name, minor_units, symbol, is_active) VALUES
  ('MKD', 'Macedonian denar', 2, 'ден', true),
  ('RSD', 'Serbian dinar', 2, 'дин', true),
  ('CHF', 'Swiss franc', 2, 'CHF', true)
ON CONFLICT (code) DO NOTHING;

-- --- Listings: where an imported listing came from ------------------------------------------------
ALTER TABLE listing.listings
  ADD COLUMN source_url text,
  ADD COLUMN source_site text,
  ADD COLUMN imported_at timestamptz;
CREATE INDEX ix_listings_source ON listing.listings (source_site) WHERE source_site IS NOT NULL;

-- Duplicate detection looks for neighbours in the same category / location.
CREATE INDEX ix_listings_dupe_scan ON listing.listings (category_id, transaction_type, location_id)
  WHERE status IN ('active','pending_review','reserved','under_offer');

-- --- Trust: badges stored next to the score --------------------------------------------------------
ALTER TABLE trust.scores ADD COLUMN badges text[] NOT NULL DEFAULT '{}';

-- --- Reports: one open report per reporter and subject ---------------------------------------------
CREATE UNIQUE INDEX ux_reports_open_once ON trust.reports (reporter_account_id, subject_type, subject_id)
  WHERE status IN ('open','in_review');

-- --- MFA: one active factor of each kind per user ---------------------------------------------------
CREATE UNIQUE INDEX ux_mfa_kind ON identity.mfa_factors (user_id, kind) WHERE verified_at IS NOT NULL;

-- --- Homepage: homes first, vehicles second (as specified) --------------------------------------------
UPDATE admin.homepage_sections SET sort_order = 10 WHERE key = 'hero' AND country_code IS NULL;
UPDATE admin.homepage_sections SET key = 'homes', sort_order = 20,
       config = '{"title": {"en": "Homes", "sq": "Shtëpi", "ar": "عقارات", "it": "Case"},
                  "query": {"sector": "real_estate"}, "sort": "newest", "limit": 8}'
 WHERE key = 'homes_tirana' AND country_code IS NULL;
UPDATE admin.homepage_sections SET key = 'vehicles', sort_order = 30,
       config = '{"title": {"en": "Vehicles", "sq": "Automjete", "ar": "سيارات ومركبات", "it": "Veicoli"},
                  "query": {"sector": "vehicles"}, "sort": "newest", "limit": 8}'
 WHERE key = 'cars' AND country_code IS NULL;
UPDATE admin.homepage_sections SET sort_order = 40 WHERE key = 'places' AND country_code IS NULL;
UPDATE admin.homepage_sections SET sort_order = 50 WHERE key = 'latest' AND country_code IS NULL;
UPDATE admin.homepage_sections SET is_active = false WHERE key = 'sectors' AND country_code IS NULL;

-- --- Settings used by the new features ------------------------------------------------------------------
INSERT INTO admin.settings (key, value, description) VALUES
 ('admin.require_mfa', 'true', 'Staff must use an authenticator app to open the dashboard'),
 ('trust.reports_to_open_case', '3', 'Open reports on one listing/account before a moderation case opens automatically'),
 ('fx.provider_url', '"https://open.er-api.com/v6/latest/EUR"', 'Daily exchange rates source (JSON with a "rates" object, base EUR)'),
 ('import.max_images', '30', 'Images copied when a seller imports a listing from a link'),
 ('listing.min_photos_recommended', '{"real_estate": 8, "vehicles": 10}', 'Photo count the listing assistant recommends')
ON CONFLICT (key) DO NOTHING;

INSERT INTO admin.feature_flags (key, enabled, rules) VALUES
 ('voice_search', true, '{}'),
 ('listing_import', true, '{}'),
 ('price_insight', true, '{}')
ON CONFLICT (key) DO NOTHING;

-- --- Sessions remember whether they passed a second factor ------------------------------------------
ALTER TABLE identity.refresh_tokens ADD COLUMN mfa boolean NOT NULL DEFAULT false;
