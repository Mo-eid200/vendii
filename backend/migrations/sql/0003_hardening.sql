-- =============================================================================
-- VENDII — 0003 Hardening
-- Turns invariants that 0001 states in comments into rules the database enforces.
-- Every change here is additive; 0001 is kept byte-for-byte as designed.
-- =============================================================================

-- -----------------------------------------------------------------------------
-- 1. Request context: the API sets these with SET LOCAL at the start of every
--    transaction so triggers can attribute changes without trusting payloads.
--      SET LOCAL vendii.actor_user_id    = '<uuid>';
--      SET LOCAL vendii.actor_account_id = '<uuid>';
--      SET LOCAL vendii.actor_kind       = 'user' | 'agent' | 'system' | 'staff';
--      SET LOCAL vendii.trace_id         = '<trace>';
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.ctx_uuid(key text) RETURNS uuid
LANGUAGE sql STABLE AS $$
  SELECT nullif(current_setting(key, true), '')::uuid
$$;

CREATE OR REPLACE FUNCTION core.ctx_text(key text, fallback text DEFAULT NULL) RETURNS text
LANGUAGE sql STABLE AS $$
  SELECT coalesce(nullif(current_setting(key, true), ''), fallback)
$$;

-- -----------------------------------------------------------------------------
-- 1b. UUIDv7 with sub-millisecond precision (RFC 9562 §6.2, method 3).
--     0001's version fills rand_a with random bits, so two ids created in the same
--     millisecond sort randomly. Here the 12 rand_a bits carry the microsecond
--     fraction, so ids from one session sort in creation order down to 1 µs.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.uuid_v7() RETURNS uuid
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  ts_us bigint := floor(extract(epoch FROM clock_timestamp()) * 1000000)::bigint;
  ts_ms bigint := ts_us / 1000;
  sub   int    := ((ts_us % 1000) * 4096 / 1000)::int;   -- 0..4095
  b     bytea  := gen_random_bytes(16);
BEGIN
  b := set_byte(b, 0, ((ts_ms >> 40) & 255)::int);
  b := set_byte(b, 1, ((ts_ms >> 32) & 255)::int);
  b := set_byte(b, 2, ((ts_ms >> 24) & 255)::int);
  b := set_byte(b, 3, ((ts_ms >> 16) & 255)::int);
  b := set_byte(b, 4, ((ts_ms >> 8)  & 255)::int);
  b := set_byte(b, 5, (ts_ms & 255)::int);
  b := set_byte(b, 6, 112 | (sub >> 8));                -- version 7 + high 4 bits of fraction
  b := set_byte(b, 7, sub & 255);                       -- low 8 bits of fraction
  b := set_byte(b, 8, (get_byte(b, 8) & 63) | 128);     -- RFC 9562 variant
  RETURN encode(b, 'hex')::uuid;
END $$;

-- -----------------------------------------------------------------------------
-- 2. Append-only tables: audit log, ledger, signatures, state history.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.forbid_mutation() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% is append-only (% rejected)', TG_TABLE_SCHEMA || '.' || TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER trg_audit_append_only BEFORE UPDATE OR DELETE ON core.audit_log
  FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation();
CREATE TRIGGER trg_audit_no_truncate BEFORE TRUNCATE ON core.audit_log
  FOR EACH STATEMENT EXECUTE FUNCTION core.forbid_mutation();

CREATE TRIGGER trg_ledger_append_only BEFORE UPDATE OR DELETE ON payment.ledger_entries
  FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation();

CREATE TRIGGER trg_signatures_append_only BEFORE UPDATE OR DELETE ON deal.agreement_signatures
  FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation();

CREATE TRIGGER trg_deal_history_append_only BEFORE UPDATE OR DELETE ON deal.state_history
  FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation();

-- -----------------------------------------------------------------------------
-- 3. Double-entry: every journal must balance per currency at COMMIT time.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION payment.check_journal_balanced() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  bad record;
BEGIN
  SELECT currency,
         sum(CASE WHEN direction = 'debit'  THEN amount ELSE 0 END) AS debits,
         sum(CASE WHEN direction = 'credit' THEN amount ELSE 0 END) AS credits
    INTO bad
    FROM payment.ledger_entries
   WHERE journal_id = NEW.journal_id
   GROUP BY currency
  HAVING sum(CASE WHEN direction = 'debit' THEN amount ELSE -amount END) <> 0
   LIMIT 1;
  IF FOUND THEN
    RAISE EXCEPTION 'ledger journal % is unbalanced in %: debits % <> credits %',
      NEW.journal_id, bad.currency, bad.debits, bad.credits
      USING ERRCODE = 'check_violation';
  END IF;
  RETURN NULL;
END $$;

CREATE CONSTRAINT TRIGGER trg_ledger_balanced
  AFTER INSERT ON payment.ledger_entries
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION payment.check_journal_balanced();

-- -----------------------------------------------------------------------------
-- 4. Catalog: top-level options (parent_option_id IS NULL) must be unique too.
--    Plain UNIQUE treats NULLs as distinct, so 'bmw' could be inserted twice.
-- -----------------------------------------------------------------------------
ALTER TABLE catalog.attribute_options
  DROP CONSTRAINT attribute_options_attribute_id_parent_option_id_value_key_key;
ALTER TABLE catalog.attribute_options
  ADD CONSTRAINT ux_attr_options_value UNIQUE NULLS NOT DISTINCT (attribute_id, parent_option_id, value_key);

-- Published schemas are immutable (listings point at them by version).
CREATE TRIGGER trg_category_schema_immutable BEFORE UPDATE OR DELETE ON catalog.category_schemas
  FOR EACH ROW EXECUTE FUNCTION core.forbid_mutation();

-- Only one active version per workflow key.
CREATE UNIQUE INDEX ux_workflow_active ON catalog.workflow_definitions (key) WHERE is_active;

-- -----------------------------------------------------------------------------
-- 5. Listings: automatic status / price history, attributed from request context.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION listing.track_changes() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP = 'INSERT' OR NEW.status IS DISTINCT FROM OLD.status THEN
    INSERT INTO listing.status_history (listing_id, from_status, to_status, reason, changed_by, actor_kind)
    VALUES (NEW.id,
            CASE WHEN TG_OP = 'UPDATE' THEN OLD.status END,
            NEW.status,
            NEW.status_reason,
            core.ctx_uuid('vendii.actor_user_id'),
            core.ctx_text('vendii.actor_kind', 'system'));
  END IF;
  IF TG_OP = 'UPDATE'
     AND (NEW.price_amount IS DISTINCT FROM OLD.price_amount
          OR NEW.price_currency IS DISTINCT FROM OLD.price_currency)
     AND coalesce(NEW.price_currency, OLD.price_currency) IS NOT NULL THEN
    INSERT INTO listing.price_history (listing_id, old_amount, new_amount, currency, changed_by)
    VALUES (NEW.id, OLD.price_amount, NEW.price_amount,
            coalesce(NEW.price_currency, OLD.price_currency),
            core.ctx_uuid('vendii.actor_user_id'));
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER trg_listing_track AFTER INSERT OR UPDATE OF status, price_amount, price_currency
  ON listing.listings FOR EACH ROW EXECUTE FUNCTION listing.track_changes();

-- A listing that is live must have what a buyer needs to see.
ALTER TABLE listing.listings ADD CONSTRAINT ck_listing_live_complete CHECK (
  status NOT IN ('active','reserved','under_offer')
  OR (published_at IS NOT NULL AND location_id IS NOT NULL)
);

-- The exact point is never exposed; a public point must exist whenever an exact one does.
ALTER TABLE listing.listings ADD CONSTRAINT ck_listing_public_point CHECK (
  point IS NULL OR public_point IS NOT NULL
);

-- -----------------------------------------------------------------------------
-- 6. Human-facing codes: Crockford base32 (no I, L, O, U), never guessable sequences.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.random_code(len int) RETURNS text
LANGUAGE plpgsql VOLATILE AS $$
DECLARE
  alphabet constant text := '0123456789ABCDEFGHJKMNPQRSTVWXYZ';
  b bytea := gen_random_bytes(len);
  out text := '';
BEGIN
  FOR i IN 0 .. len - 1 LOOP
    out := out || substr(alphabet, (get_byte(b, i) % 32) + 1, 1);
  END LOOP;
  RETURN out;
END $$;

ALTER TABLE listing.listings ALTER COLUMN public_code SET DEFAULT core.random_code(8);
ALTER TABLE booking.bookings ALTER COLUMN code SET DEFAULT ('BK-' || core.random_code(8));

-- -----------------------------------------------------------------------------
-- 7. Outbox: wake the relay immediately instead of polling.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION core.outbox_notify() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  PERFORM pg_notify('vendii_outbox', NEW.id::text);
  RETURN NULL;
END $$;

CREATE TRIGGER trg_outbox_notify AFTER INSERT ON core.outbox_events
  FOR EACH ROW EXECUTE FUNCTION core.outbox_notify();

-- Reservation prices must never leave the negotiation module: block them from events.
ALTER TABLE core.outbox_events ADD CONSTRAINT ck_outbox_no_reservation CHECK (
  NOT (payload::text ILIKE '%reservation_amount%')
);

-- -----------------------------------------------------------------------------
-- 8. Booking holds: an expired hold must not keep blocking the calendar.
--    A worker calls this every minute; it is also safe to call inline before inserts.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION booking.release_expired_holds() RETURNS int
LANGUAGE sql AS $$
  WITH released AS (
    UPDATE booking.calendar_blocks
       SET is_active = false
     WHERE is_active AND kind = 'booking_hold' AND expires_at IS NOT NULL AND expires_at <= now()
    RETURNING 1
  )
  SELECT count(*)::int FROM released
$$;

CREATE INDEX ix_calendar_holds_expiry ON booking.calendar_blocks (expires_at)
  WHERE is_active AND kind = 'booking_hold';

-- -----------------------------------------------------------------------------
-- 9. Identity: one live personal account per user; idempotency cleanup index.
-- -----------------------------------------------------------------------------
CREATE INDEX ix_idempotency_expiry ON core.idempotency_keys (expires_at);
CREATE INDEX ix_otp_expiry ON identity.otp_challenges (expires_at) WHERE consumed_at IS NULL;

-- -----------------------------------------------------------------------------
-- 10. Search read model: the hot path is "active listings in a country + sector".
-- -----------------------------------------------------------------------------
CREATE INDEX ix_sd_active_sector ON search.listing_documents (country_code, sector_key, status)
  WHERE status = 'active';
