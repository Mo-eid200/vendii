-- 0037 — Companies, part 1: a company phone buyers can reach, owner / broker / company on every listing (and a
-- search filter for it), the listing's clock starting when it actually goes live, and a promotion picked while a
-- listing waits for review kept until it can be bought.

-- 1. Company phone. A business account has no person behind it, so its number lives in contact_channels, proved by
--    a WhatsApp code sent to that number (or copied from the verified phone of the owner or admin who sets it).
ALTER TABLE identity.otp_challenges DROP CONSTRAINT IF EXISTS otp_challenges_purpose_check;
ALTER TABLE identity.otp_challenges ADD CONSTRAINT otp_challenges_purpose_check CHECK (purpose IN
  ('login','verify_phone','verify_email','reset_password','step_up','verify_business_email','verify_business_phone'));

-- One number per kind per account: keep the newest verified row if an older copy exists, then enforce it.
DELETE FROM identity.contact_channels c
 USING identity.contact_channels newer
 WHERE newer.account_id = c.account_id AND newer.kind = c.kind AND newer.id <> c.id
   AND (newer.verified_at IS NOT NULL, newer.created_at, newer.id) > (c.verified_at IS NOT NULL, c.created_at, c.id);
CREATE UNIQUE INDEX IF NOT EXISTS ux_contact_account_kind ON identity.contact_channels (account_id, kind);

-- 2. Who is offering the listing. People pick owner or broker; a company's listing carries the company's kind.
CREATE OR REPLACE FUNCTION listing.org_listing_seller_type(kind text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE kind
    WHEN 'real_estate_agency' THEN 'agency' WHEN 'property_manager' THEN 'property_manager'
    WHEN 'developer' THEN 'developer' WHEN 'dealership' THEN 'dealer' WHEN 'car_rental' THEN 'dealer'
    ELSE 'business' END $$;

-- The three groups buyers filter by.
CREATE OR REPLACE FUNCTION listing.seller_role(seller_type text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN seller_type IN ('owner','private') THEN 'owner'
              WHEN seller_type IN ('individual_broker','licensed_agent') THEN 'broker'
              ELSE 'company' END $$;

-- Listings a company posted before this release were stored as 'owner'.
UPDATE listing.listings l SET seller_type = listing.org_listing_seller_type(o.kind)
  FROM identity.accounts a JOIN identity.organizations o ON o.id = a.organization_id
 WHERE a.id = l.account_id AND a.kind = 'organization'
   AND l.seller_type IS DISTINCT FROM listing.org_listing_seller_type(o.kind);

-- Search cards carry the group; the filter reads it from its own column.
UPDATE search.listing_documents d
   SET card = jsonb_set(d.card, '{seller,role}', to_jsonb(listing.seller_role(l.seller_type)))
  FROM listing.listings l
 WHERE l.id = d.listing_id AND jsonb_typeof(d.card -> 'seller') = 'object';
ALTER TABLE search.listing_documents
  ADD COLUMN IF NOT EXISTS seller_role text GENERATED ALWAYS AS (card #>> '{seller,role}') STORED;
CREATE INDEX IF NOT EXISTS ix_sd_seller_role ON search.listing_documents (country_code, seller_role)
  WHERE status = 'active';

-- 3. A listing held for review starts its 30 days (or its plan's length) when staff approve it, not when it was sent.
UPDATE listing.listings SET expires_at = NULL, expiry_reminded_at = NULL
 WHERE status = 'pending_review' AND deleted_at IS NULL;

-- 4. Promotion picked while the listing waited for review: kept with the listing until it is bought or cleared.
ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS promotion_pick jsonb;
ALTER TABLE listing.listings DROP CONSTRAINT IF EXISTS listings_promotion_pick_shape;
ALTER TABLE listing.listings ADD CONSTRAINT listings_promotion_pick_shape
  CHECK (promotion_pick IS NULL OR (jsonb_typeof(promotion_pick) = 'object' AND octet_length(promotion_pick::text) <= 4000));
