-- =============================================================================
-- 0023 — readable listing codes, listings go live at once unless they look copied
--
-- 1. Listing codes are letters + number, one prefix per sector: VH-482913 (homes), VC-… (vehicles),
--    VJ-… (jobs), VX-… (anything else). Stored without the hyphen (codes are normalised on lookup);
--    the old random codes stay valid as legacy_code so links already shared keep working.
-- 2. New listings no longer wait for a person: listing.require_review_first_n drops to 0. Publishing
--    holds a listing back only when its photos or details match another account's listing.
-- 3. Listings stuck in review with nothing against them go live.
-- =============================================================================

CREATE OR REPLACE FUNCTION listing.code_prefix(sector text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE sector WHEN 'real_estate' THEN 'VH' WHEN 'vehicles' THEN 'VC' WHEN 'jobs' THEN 'VJ' ELSE 'VX' END
$$;

CREATE OR REPLACE FUNCTION listing.new_code(sector text) RETURNS text
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  candidate text;
  digits int := 6;
BEGIN
  FOR attempt IN 1 .. 40 LOOP
    IF attempt > 12 THEN digits := 7; END IF;
    IF attempt > 28 THEN digits := 8; END IF;
    candidate := listing.code_prefix(sector)
      || (floor(random() * (9 * 10 ^ (digits - 1)))::bigint + (10 ^ (digits - 1))::bigint)::text;
    IF NOT EXISTS (SELECT 1 FROM listing.listings WHERE public_code = candidate OR legacy_code = candidate) THEN
      RETURN candidate;
    END IF;
  END LOOP;
  RAISE EXCEPTION 'could not find a free listing code for %', sector;
END $$;

ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS legacy_code text;
CREATE UNIQUE INDEX IF NOT EXISTS ux_listings_legacy_code ON listing.listings (legacy_code) WHERE legacy_code IS NOT NULL;

ALTER TABLE listing.listings ALTER COLUMN public_code DROP DEFAULT;

CREATE OR REPLACE FUNCTION listing.assign_code() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.public_code IS NULL OR NEW.public_code = '' THEN
    NEW.public_code := listing.new_code(NEW.sector_key);
  END IF;
  RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS trg_listing_code ON listing.listings;
CREATE TRIGGER trg_listing_code BEFORE INSERT ON listing.listings
  FOR EACH ROW EXECUTE FUNCTION listing.assign_code();

-- Re-code existing listings (keeping the old code for old links).
DO $$
DECLARE r record;
BEGIN
  FOR r IN SELECT id, sector_key, public_code FROM listing.listings
            WHERE public_code !~ '^V[HCJX][0-9]{6,8}$' ORDER BY created_at LOOP
    UPDATE listing.listings SET legacy_code = r.public_code, public_code = listing.new_code(r.sector_key) WHERE id = r.id;
  END LOOP;
END $$;

-- Search cards carry the code; keep them in step (search text refreshes on the next reindex).
UPDATE search.listing_documents d SET card = jsonb_set(d.card, '{code}', to_jsonb(l.public_code))
  FROM listing.listings l WHERE l.id = d.listing_id AND d.card->>'code' IS DISTINCT FROM l.public_code;

-- Listings go live at once; the owner can still ask for the first N to be reviewed from the dashboard.
INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.require_review_first_n', '0', 'New accounts: first N listings go to pending_review'),
 ('listing.hold_suspected_duplicates', 'true', 'Hold a listing for review when its photos or details match another account''s listing')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value
  WHERE admin.settings.key = 'listing.require_review_first_n' AND admin.settings.value = '2';

-- Waiting in review with no open case against them → live now, announced like any publish
-- (search index, nearby places, duplicate check all run from the event).
WITH released AS (
  UPDATE listing.listings l SET status = 'active', status_reason = NULL, published_at = coalesce(l.published_at, now()),
         expires_at = greatest(coalesce(l.expires_at, now()), now() + interval '30 days'), bumped_at = now()
   WHERE l.status = 'pending_review' AND l.deleted_at IS NULL
     AND coalesce(l.duplicate_risk, 0) < 75
     AND NOT EXISTS (SELECT 1 FROM trust.moderation_cases c WHERE c.subject_type = 'listing' AND c.subject_id = l.id
                      AND c.status <> 'resolved')
  RETURNING l.id, l.account_id, l.transaction_type, l.category_id
)
INSERT INTO core.outbox_events (event_type, aggregate_type, aggregate_id, actor_account_id, actor_kind, payload)
SELECT 'listing.published', 'listing', r.id, r.account_id, 'system',
       jsonb_build_object('category_path', c.path::text, 'transaction_type', r.transaction_type, 'released', true)
  FROM released r JOIN catalog.categories c ON c.id = r.category_id;
