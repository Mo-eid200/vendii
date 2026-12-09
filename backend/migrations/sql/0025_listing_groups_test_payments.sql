-- =============================================================================
-- 0025 — one flat/car/job offered by several businesses shows once in search; test payments for launch
-- =============================================================================

-- Listings that are the same item (an owner and an agency, or agencies with a plan) share a group.
ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS group_id uuid;
CREATE INDEX IF NOT EXISTS ix_listings_group ON listing.listings (group_id) WHERE group_id IS NOT NULL;

-- Search shows a group through one listing (the most promoted, then the first published); its card says how
-- many others offer it.
ALTER TABLE search.listing_documents ADD COLUMN IF NOT EXISTS group_lead boolean NOT NULL DEFAULT true;
CREATE INDEX IF NOT EXISTS ix_docs_lead ON search.listing_documents (country_code, sector_key) WHERE group_lead AND status = 'active';

INSERT INTO admin.settings (key, value, description) VALUES
 ('payments.allow_test_in_production', 'true',
  'Allow test payments (no money moves) on the live site, to try promotions, banners and plans before the card gateway is live. Turn off when 2Checkout is set up.')
ON CONFLICT (key) DO NOTHING;
