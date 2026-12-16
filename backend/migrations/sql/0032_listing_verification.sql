-- Verified listings: the owner sends proof (ownership papers, or asks for a visit), staff check it, and the listing
-- shows a "Verified" badge and can be filtered on in search. Real estate only (enforced in the service).

CREATE TABLE listing.verifications (
  id                      uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id              uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  requested_by_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  requested_by_user_id    uuid NOT NULL REFERENCES identity.users(id),
  method                  text NOT NULL CHECK (method IN ('documents','visit')),
  status                  text NOT NULL DEFAULT 'pending'
                          CHECK (status IN ('pending','verified','rejected','withdrawn','expired')),
  -- private files (purpose 'verification'); only the owner and staff can open them
  document_asset_ids      uuid[] NOT NULL DEFAULT '{}',
  note                    text CHECK (char_length(note) <= 1000),
  reviewed_by             uuid REFERENCES identity.users(id),
  decided_at              timestamptz,
  reason                  text CHECK (char_length(reason) <= 500),
  expires_at              timestamptz,
  expired_reason          text CHECK (expired_reason IN ('time','listing_changed')),
  created_at              timestamptz NOT NULL DEFAULT now(),
  updated_at              timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_lv_docs CHECK (cardinality(document_asset_ids) <= 5),
  CONSTRAINT ck_lv_proof CHECK (method = 'visit' OR cardinality(document_asset_ids) >= 1),
  CONSTRAINT ck_lv_decided CHECK ((status IN ('verified','rejected')) = (decided_at IS NOT NULL)
                                  OR status IN ('expired'))
);
-- One request in review at a time, and one live badge, per listing.
CREATE UNIQUE INDEX ux_lv_pending ON listing.verifications (listing_id) WHERE status = 'pending';
CREATE UNIQUE INDEX ux_lv_verified ON listing.verifications (listing_id) WHERE status = 'verified';
CREATE INDEX ix_lv_queue ON listing.verifications (status, created_at);
CREATE INDEX ix_lv_expiry ON listing.verifications (expires_at) WHERE status = 'verified';
SELECT core.add_touch_trigger('listing.verifications');

-- What staff checked is where the property is, what it is, how big it is and who offers it. When one of those
-- changes, the badge no longer holds; the owner can ask again.
CREATE OR REPLACE FUNCTION listing.expire_verification_on_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.location_id IS DISTINCT FROM OLD.location_id
     OR NEW.point IS DISTINCT FROM OLD.point
     OR NEW.address IS DISTINCT FROM OLD.address
     OR NEW.category_id IS DISTINCT FROM OLD.category_id
     OR NEW.account_id IS DISTINCT FROM OLD.account_id
     OR (NEW.attributes -> 'area_m2') IS DISTINCT FROM (OLD.attributes -> 'area_m2')
     OR (NEW.attributes -> 'land_area_m2') IS DISTINCT FROM (OLD.attributes -> 'land_area_m2') THEN
    UPDATE listing.verifications SET status = 'expired', expired_reason = 'listing_changed'
     WHERE listing_id = NEW.id AND status IN ('verified','pending');
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_listing_verification_change
  AFTER UPDATE OF location_id, point, address, category_id, account_id, attributes ON listing.listings
  FOR EACH ROW EXECUTE FUNCTION listing.expire_verification_on_change();

INSERT INTO admin.settings (key, value, description) VALUES
 ('listing_verification.valid_days', '365', 'How long a "Verified" badge lasts before the owner has to ask again (30 to 1095 days).')
ON CONFLICT (key) DO NOTHING;
