-- VENDII database invariant tests. Run against a migrated database:
--   psql -v ON_ERROR_STOP=1 -d vendii -f tests/sql/test_invariants.sql
-- Everything runs in one transaction that is rolled back; the database is left untouched.
\set QUIET on
BEGIN;

CREATE FUNCTION pg_temp.expect_error(stmt text, expected_state text, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  BEGIN
    EXECUTE stmt;
    SET CONSTRAINTS ALL IMMEDIATE;   -- fire deferred triggers inside this subtransaction
  EXCEPTION WHEN OTHERS THEN
    IF SQLSTATE <> expected_state THEN
      RAISE EXCEPTION 'FAIL %: expected SQLSTATE %, got % (%)', label, expected_state, SQLSTATE, SQLERRM;
    END IF;
    RAISE NOTICE 'ok   %', label;
    RETURN;
  END;
  RAISE EXCEPTION 'FAIL %: statement succeeded but should have failed', label;
END $$;

CREATE FUNCTION pg_temp.expect(cond boolean, label text) RETURNS void
LANGUAGE plpgsql AS $$
BEGIN
  IF cond IS DISTINCT FROM true THEN RAISE EXCEPTION 'FAIL %', label; END IF;
  RAISE NOTICE 'ok   %', label;
END $$;

-- Fixtures ----------------------------------------------------------------------
INSERT INTO identity.users (id, email, phone_e164, phone_verified_at)
VALUES ('00000000-0000-7000-8000-000000000001', 'seller@test.vendii', '+355690000001', now()),
       ('00000000-0000-7000-8000-000000000002', 'buyer@test.vendii',  '+355690000002', now());
INSERT INTO identity.accounts (id, kind, user_id, display_name, country_code)
VALUES ('00000000-0000-7000-8000-00000000000a', 'individual', '00000000-0000-7000-8000-000000000001', 'Seller', 'AL'),
       ('00000000-0000-7000-8000-00000000000b', 'individual', '00000000-0000-7000-8000-000000000002', 'Buyer',  'AL');
INSERT INTO catalog.category_schemas (category_id, version, json_schema, ui_schema)
SELECT id, 9999, '{}', '{}' FROM catalog.categories WHERE path = 'real_estate.residential.apartments';

SET LOCAL vendii.actor_user_id = '00000000-0000-7000-8000-000000000001';
SET LOCAL vendii.actor_kind = 'user';

INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id,
                              transaction_type, schema_version, country_code, title, original_locale,
                              price_amount, price_currency, location_id)
SELECT '00000000-0000-7000-8000-0000000000f1', '00000000-0000-7000-8000-00000000000a',
       '00000000-0000-7000-8000-000000000001', 'owner', 'real_estate', c.id, 'sale', 9999, 'AL',
       'Apartment in Blloku', 'sq', 15000000, 'EUR', l.id
  FROM catalog.categories c, geo.locations l
 WHERE c.path = 'real_estate.residential.apartments' AND l.path = 'al.tirana.tirana.blloku';

-- 1. Codes -----------------------------------------------------------------------
SELECT pg_temp.expect((SELECT public_code ~ '^[0-9A-HJKMNP-TV-Z]{8}$' FROM listing.listings
                        WHERE id = '00000000-0000-7000-8000-0000000000f1'), 'listing gets a Crockford public_code');
SELECT pg_temp.expect((SELECT substr(core.uuid_v7()::text, 15, 1) = '7'), 'uuid_v7 sets version nibble 7');
DO $$
DECLARE prev uuid := core.uuid_v7(); cur uuid; bad int := 0;
BEGIN
  FOR i IN 1..2000 LOOP
    cur := core.uuid_v7();
    IF cur <= prev THEN bad := bad + 1; END IF;
    prev := cur;
  END LOOP;
  -- Ties inside the same microsecond are allowed to fall either way; they must be rare.
  IF bad > 20 THEN RAISE EXCEPTION 'FAIL uuid_v7 ordering: % of 2000 out of order', bad; END IF;
  RAISE NOTICE 'ok   uuid_v7 is time-ordered (% of 2000 same-µs ties)', bad;
END $$;

-- 2. Listing history triggers ------------------------------------------------------
SELECT pg_temp.expect((SELECT count(*) = 1 FROM listing.status_history
                        WHERE listing_id = '00000000-0000-7000-8000-0000000000f1' AND to_status = 'draft'),
                      'insert writes initial status_history');
UPDATE listing.listings SET status = 'active', published_at = now()
 WHERE id = '00000000-0000-7000-8000-0000000000f1';
UPDATE listing.listings SET price_amount = 14500000
 WHERE id = '00000000-0000-7000-8000-0000000000f1';
SELECT pg_temp.expect((SELECT changed_by = '00000000-0000-7000-8000-000000000001' AND from_status = 'draft'
                         FROM listing.status_history
                        WHERE listing_id = '00000000-0000-7000-8000-0000000000f1' AND to_status = 'active'),
                      'status change attributed to request actor');
SELECT pg_temp.expect((SELECT old_amount = 15000000 AND new_amount = 14500000 FROM listing.price_history
                        WHERE listing_id = '00000000-0000-7000-8000-0000000000f1'),
                      'price change recorded in price_history');
SELECT pg_temp.expect_error($$UPDATE listing.listings SET location_id = NULL
                              WHERE id = '00000000-0000-7000-8000-0000000000f1'$$, '23514',
                            'active listing must keep a location');
SELECT pg_temp.expect_error($$UPDATE listing.listings SET price_amount = 1, price_currency = NULL
                              WHERE id = '00000000-0000-7000-8000-0000000000f1'$$, '23514',
                            'price amount and currency travel together');

-- 3. Append-only tables -------------------------------------------------------------
INSERT INTO core.audit_log (actor_kind, action, target_type) VALUES ('system', 'test.write', 'test');
SELECT pg_temp.expect_error($$UPDATE core.audit_log SET action = 'tampered'$$, '42501', 'audit_log rejects UPDATE');
SELECT pg_temp.expect_error($$DELETE FROM core.audit_log$$, '42501', 'audit_log rejects DELETE');
SELECT pg_temp.expect_error($$UPDATE catalog.category_schemas SET ui_schema = '{"x":1}'$$, '42501',
                            'published category schema is immutable');

-- 4. Double-entry ledger -------------------------------------------------------------
SELECT pg_temp.expect_error($$
  INSERT INTO payment.ledger_entries (journal_id, account_code, direction, amount, currency) VALUES
   ('00000000-0000-7000-8000-0000000000e1', 'asset:paysera',      'debit',  1000, 'EUR'),
   ('00000000-0000-7000-8000-0000000000e1', 'revenue:promotions', 'credit',  900, 'EUR')
$$, '23514', 'unbalanced journal rejected at commit');
SAVEPOINT balanced;
INSERT INTO payment.ledger_entries (journal_id, account_code, direction, amount, currency) VALUES
 ('00000000-0000-7000-8000-0000000000e2', 'asset:paysera',      'debit',  1000, 'EUR'),
 ('00000000-0000-7000-8000-0000000000e2', 'revenue:promotions', 'credit',  820, 'EUR'),
 ('00000000-0000-7000-8000-0000000000e2', 'tax:vat_payable',    'credit',  180, 'EUR');
SET CONSTRAINTS ALL IMMEDIATE;
SELECT pg_temp.expect(true, 'balanced 3-line journal (net + VAT) accepted');
SET CONSTRAINTS ALL DEFERRED;
SELECT pg_temp.expect_error($$DELETE FROM payment.ledger_entries$$, '42501', 'ledger rejects DELETE');

-- 5. Booking: no double booking, holds expire -----------------------------------------
INSERT INTO booking.calendar_blocks (listing_id, period, kind)
VALUES ('00000000-0000-7000-8000-0000000000f1', daterange('2027-07-01', '2027-07-08'), 'booking');
SELECT pg_temp.expect_error($$
  INSERT INTO booking.calendar_blocks (listing_id, period, kind)
  VALUES ('00000000-0000-7000-8000-0000000000f1', daterange('2027-07-07', '2027-07-10'), 'booking')
$$, '23P01', 'overlapping stay rejected by exclusion constraint');
INSERT INTO booking.calendar_blocks (listing_id, period, kind)
VALUES ('00000000-0000-7000-8000-0000000000f1', daterange('2027-07-08', '2027-07-10'), 'booking');
SELECT pg_temp.expect(true, 'back-to-back stay (checkout day = checkin day) accepted');
INSERT INTO booking.calendar_blocks (listing_id, period, kind, expires_at)
VALUES ('00000000-0000-7000-8000-0000000000f1', daterange('2027-08-01', '2027-08-03'), 'booking_hold', now() - interval '1 minute');
SELECT pg_temp.expect(booking.release_expired_holds() = 1, 'expired hold released');
INSERT INTO booking.calendar_blocks (listing_id, period, kind)
VALUES ('00000000-0000-7000-8000-0000000000f1', daterange('2027-08-01', '2027-08-03'), 'booking');
SELECT pg_temp.expect(true, 'dates of a released hold can be booked');

-- 6. Catalog -------------------------------------------------------------------------
SELECT pg_temp.expect_error($$
  INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n)
  SELECT id, 'bmw', '{"en":"BMW"}' FROM catalog.attribute_definitions WHERE key = 'make'
$$, '23505', 'duplicate top-level option rejected (NULLS NOT DISTINCT)');
SELECT pg_temp.expect((SELECT count(*) >= 2 FROM catalog.attribute_options o
                        JOIN catalog.attribute_options p ON p.id = o.parent_option_id
                       WHERE p.value_key = 'tesla'), 'models hang under their make');

-- 7. Outbox --------------------------------------------------------------------------
SELECT pg_temp.expect_error($$
  INSERT INTO core.outbox_events (event_type, aggregate_type, aggregate_id, payload)
  VALUES ('offer.created', 'negotiation', core.uuid_v7(), '{"reservation_amount": 1}')
$$, '23514', 'reservation price can never be written to the outbox');

-- 8. Identity ------------------------------------------------------------------------
SELECT pg_temp.expect_error($$
  INSERT INTO identity.users (email, phone_e164, phone_verified_at) VALUES ('x@test.vendii', '+355690000001', now())
$$, '23505', 'a phone can be verified by only one user');
INSERT INTO identity.users (email, phone_e164) VALUES ('family@test.vendii', '+355690000001');
SELECT pg_temp.expect(true, 'shared phone allowed while unverified');
SELECT pg_temp.expect_error($$
  INSERT INTO identity.accounts (kind, user_id, organization_id, display_name)
  VALUES ('individual', NULL, NULL, 'Ghost')
$$, '23514', 'individual account needs a user');

-- 9. Negotiation -----------------------------------------------------------------------
INSERT INTO messaging.conversations (id, kind, listing_id) VALUES
  ('00000000-0000-7000-8000-0000000000c1', 'listing', '00000000-0000-7000-8000-0000000000f1');
INSERT INTO negotiation.negotiations (listing_id, conversation_id, buyer_account_id, seller_account_id, currency)
VALUES ('00000000-0000-7000-8000-0000000000f1', '00000000-0000-7000-8000-0000000000c1',
        '00000000-0000-7000-8000-00000000000b', '00000000-0000-7000-8000-00000000000a', 'EUR');
SELECT pg_temp.expect_error($$
  INSERT INTO negotiation.negotiations (listing_id, conversation_id, buyer_account_id, seller_account_id, currency)
  VALUES ('00000000-0000-7000-8000-0000000000f1', '00000000-0000-7000-8000-0000000000c1',
          '00000000-0000-7000-8000-00000000000b', '00000000-0000-7000-8000-00000000000a', 'EUR')
$$, '23505', 'one open negotiation per buyer per listing');

-- 10. Workflows --------------------------------------------------------------------------
SELECT pg_temp.expect_error($$
  INSERT INTO catalog.workflow_definitions (key, version, is_active, definition)
  VALUES ('vehicle_sale', 2, true, '{}')
$$, '23505', 'only one active version per workflow');

\echo 'all invariant tests passed'
ROLLBACK;
