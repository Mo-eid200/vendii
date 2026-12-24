-- =============================================================================
-- VENDII — 0058 Car rentals: a rental platform for vehicles, next to buying and selling
--  * A vehicle listing offered for daily or long-term rent can take bookings: dates and times, a pick-up and a
--    drop-off point (one-way allowed), with or without a driver, extras, and a price worked out on the platform.
--  * One listing can stand for several identical cars (a fleet): each booking holds one of them, and two bookings
--    of the same car never overlap (the database refuses it). The owner can block cars for maintenance.
--  * The company (or person) chooses card, cash or both, instant booking or booking on request, the cancellation
--    policy, the deposit, km limits, fuel policy, driver age and licence years, and its late fee.
--  * Pick-up and return are checked by both sides (mileage, fuel, photos); damage can be raised for 48 hours.
--  * Card payments run in test mode until a payment provider is set up: nothing here moves money. Each paid
--    booking records the platform fee and what is owed to the lessor, so payouts can follow the provider.
--  * Reviews after a rental, both ways, with the existing reviews (double-blind).
-- =============================================================================

CREATE TABLE booking.car_rental_terms (
  listing_id            uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  enabled               boolean NOT NULL DEFAULT true,
  fleet_size            smallint NOT NULL DEFAULT 1 CHECK (fleet_size BETWEEN 1 AND 500),
  weekly_discount_pct   smallint NOT NULL DEFAULT 0 CHECK (weekly_discount_pct BETWEEN 0 AND 90),
  monthly_discount_pct  smallint NOT NULL DEFAULT 0 CHECK (monthly_discount_pct BETWEEN 0 AND 90),
  driver_mode           text NOT NULL DEFAULT 'none' CHECK (driver_mode IN ('none', 'optional', 'required')),
  driver_price_day      bigint CHECK (driver_price_day BETWEEN 0 AND 100000000),
  delivery_fee          bigint CHECK (delivery_fee BETWEEN 0 AND 100000000),      -- NULL: no delivery to an address
  one_way_fee           bigint CHECK (one_way_fee BETWEEN 0 AND 100000000),       -- NULL: return where picked up
  min_days              smallint NOT NULL DEFAULT 1 CHECK (min_days BETWEEN 1 AND 365),
  max_days              smallint CHECK (max_days BETWEEN 1 AND 365),
  min_driver_age        smallint NOT NULL DEFAULT 21 CHECK (min_driver_age BETWEEN 18 AND 99),
  min_license_years     smallint NOT NULL DEFAULT 2 CHECK (min_license_years BETWEEN 0 AND 50),
  km_per_day            integer CHECK (km_per_day BETWEEN 1 AND 100000),           -- NULL: unlimited
  extra_km_fee          bigint CHECK (extra_km_fee BETWEEN 0 AND 10000000),
  fuel_policy           text NOT NULL DEFAULT 'full_to_full' CHECK (fuel_policy IN ('full_to_full', 'same_to_same', 'prepaid')),
  deposit_amount        bigint CHECK (deposit_amount BETWEEN 0 AND 10000000000),
  cancellation          text NOT NULL DEFAULT 'moderate' CHECK (cancellation IN ('flexible', 'moderate', 'strict')),
  instant_book          boolean NOT NULL DEFAULT false,
  payment_methods       text[] NOT NULL DEFAULT '{cash}'
                        CHECK (cardinality(payment_methods) BETWEEN 1 AND 2 AND payment_methods <@ ARRAY['card', 'cash']::text[]),
  late_fee_hour         bigint CHECK (late_fee_hour BETWEEN 0 AND 10000000),
  notice_hours          smallint NOT NULL DEFAULT 12 CHECK (notice_hours BETWEEN 0 AND 720),
  horizon_days          smallint NOT NULL DEFAULT 365 CHECK (horizon_days BETWEEN 30 AND 730),
  respond_hours         smallint NOT NULL DEFAULT 12 CHECK (respond_hours BETWEEN 1 AND 72),
  extras                jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(extras) = 'array'),
  rules                 text CHECK (char_length(rules) <= 2000),
  updated_at            timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('booking.car_rental_terms');

CREATE TABLE booking.car_rental_points (
  id          uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id  uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  name        text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
  address     text CHECK (char_length(address) <= 300),
  location_id uuid REFERENCES geo.locations(id),
  lat         double precision CHECK (lat BETWEEN -90 AND 90),
  lng         double precision CHECK (lng BETWEEN -180 AND 180),
  pickup      boolean NOT NULL DEFAULT true,
  dropoff     boolean NOT NULL DEFAULT true,
  sort_order  smallint NOT NULL DEFAULT 0,
  CHECK (pickup OR dropoff)
);
CREATE INDEX ix_car_rental_points ON booking.car_rental_points (listing_id, sort_order);

CREATE TABLE booking.car_rentals (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code              text NOT NULL UNIQUE,
  listing_id        uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  unit              smallint CHECK (unit BETWEEN 1 AND 500),          -- which car of the fleet; set once held
  host_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  renter_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  renter_user_id    uuid REFERENCES identity.users(id),
  period            tstzrange NOT NULL CHECK (NOT isempty(period) AND lower(period) < upper(period)),
  days              smallint NOT NULL CHECK (days BETWEEN 1 AND 365),
  pickup_point_id   uuid REFERENCES booking.car_rental_points(id) ON DELETE SET NULL,
  pickup_address    text CHECK (char_length(pickup_address) <= 300),   -- delivery to an address
  dropoff_point_id  uuid REFERENCES booking.car_rental_points(id) ON DELETE SET NULL,
  dropoff_address   text CHECK (char_length(dropoff_address) <= 300),  -- collection from an address
  with_driver       boolean NOT NULL DEFAULT false,
  driver_user_id    uuid REFERENCES identity.users(id),
  extras            jsonb NOT NULL DEFAULT '[]'::jsonb,
  quote             jsonb NOT NULL,
  currency          char(3) NOT NULL,
  total             bigint NOT NULL CHECK (total >= 0),
  deposit           bigint NOT NULL DEFAULT 0 CHECK (deposit >= 0),
  payment_method    text NOT NULL CHECK (payment_method IN ('card', 'cash')),
  payment_status    text NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid', 'paid', 'refunded', 'partly_refunded')),
  paid_test         boolean NOT NULL DEFAULT false,
  paid_at           timestamptz,
  refund_amount     bigint NOT NULL DEFAULT 0 CHECK (refund_amount >= 0),
  platform_fee      bigint NOT NULL DEFAULT 0 CHECK (platform_fee >= 0),
  payout_amount     bigint NOT NULL DEFAULT 0,
  payout_status     text NOT NULL DEFAULT 'none' CHECK (payout_status IN ('none', 'held', 'due', 'paid', 'cancelled')),
  status            text NOT NULL CHECK (status IN ('requested', 'awaiting_payment', 'confirmed', 'active', 'returned',
                                                   'completed', 'declined', 'cancelled', 'expired', 'disputed')),
  respond_by        timestamptz,
  payment_by        timestamptz,
  driver_age        smallint CHECK (driver_age BETWEEN 16 AND 120),
  license_years     smallint CHECK (license_years BETWEEN 0 AND 90),
  note              text CHECK (char_length(note) <= 1000),
  pickup_check      jsonb,
  return_check      jsonb,
  late_fee          bigint NOT NULL DEFAULT 0 CHECK (late_fee >= 0),
  extra_km_fee      bigint NOT NULL DEFAULT 0 CHECK (extra_km_fee >= 0),
  damage_amount     bigint CHECK (damage_amount >= 0),
  dispute_note      text CHECK (char_length(dispute_note) <= 2000),
  dispute_until     timestamptz,
  cancelled_by      text CHECK (cancelled_by IN ('renter', 'host', 'platform')),
  closed_reason     text CHECK (char_length(closed_reason) <= 500),
  reminder_pickup_at timestamptz,
  reminder_return_at timestamptz,
  overdue_notified_at timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (status IN ('requested', 'declined', 'expired') OR status = 'cancelled' OR unit IS NOT NULL),
  CONSTRAINT ex_car_rental_unit EXCLUDE USING gist (listing_id WITH =, unit WITH =, period WITH &&)
    WHERE (status IN ('awaiting_payment', 'confirmed', 'active'))
);
CREATE INDEX ix_car_rentals_listing ON booking.car_rentals (listing_id, lower(period));
CREATE INDEX ix_car_rentals_renter ON booking.car_rentals (renter_account_id, created_at DESC);
CREATE INDEX ix_car_rentals_host ON booking.car_rentals (host_account_id, lower(period));
CREATE INDEX ix_car_rentals_open ON booking.car_rentals (status) WHERE status IN ('requested', 'awaiting_payment', 'confirmed', 'active', 'returned');
SELECT core.add_touch_trigger('booking.car_rentals');

CREATE TABLE booking.car_rental_blocks (
  id          uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id  uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  unit        smallint CHECK (unit BETWEEN 1 AND 500),   -- NULL: every car of the listing
  period      tstzrange NOT NULL CHECK (NOT isempty(period) AND lower(period) < upper(period)),
  reason      text CHECK (char_length(reason) <= 200),
  created_by  uuid REFERENCES identity.users(id),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_car_rental_blocks ON booking.car_rental_blocks (listing_id);

-- Reviews after a rental: the renter reviews the host, the host reviews the renter.
ALTER TABLE reputation.reviews ADD COLUMN car_rental_id uuid REFERENCES booking.car_rentals(id) ON DELETE CASCADE;
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conname FROM pg_constraint
            WHERE conrelid = 'reputation.reviews'::regclass AND contype = 'c'
              AND pg_get_constraintdef(oid) LIKE '%num_nonnulls%' LOOP
    EXECUTE format('ALTER TABLE reputation.reviews DROP CONSTRAINT %I', c.conname);
  END LOOP;
END $$;
ALTER TABLE reputation.reviews ADD CONSTRAINT reviews_one_subject
  CHECK (num_nonnulls(deal_id, booking_id, appointment_id, car_rental_id) = 1);
DROP INDEX IF EXISTS reputation.ux_review_once;
CREATE UNIQUE INDEX ux_review_once ON reputation.reviews
  (coalesce(deal_id, booking_id, appointment_id, car_rental_id), reviewer_account_id, subject_role);

INSERT INTO admin.settings (key, value, description) VALUES
 ('car_rentals.platform_fee_pct', '10', 'VENDII''s share of each car rental, in percent of the rental price (0 to 50). Recorded on every booking; card payments keep it before paying the lessor.'),
 ('car_rentals.dispute_hours', '48', 'Hours after a car is returned during which either side can report damage or a problem (12 to 168).'),
 ('car_rentals.payment_minutes', '30', 'Minutes a renter has to pay by card after an instant booking or an accepted request, before the car is released (10 to 1440).')
ON CONFLICT (key) DO NOTHING;

-- Seats: what renters ask first after the dates ("does a family of five fit?"). Optional on every car, van and
-- electric vehicle, filterable in the rental search and the general one. Schemas are recompiled by `vendii migrate`.
INSERT INTO catalog.attribute_definitions (key, data_type, unit_kind, canonical_unit, label_i18n, validation, options_source, is_pii) VALUES
 ('seats', 'integer', NULL, NULL, '{"en": "Seats", "sq": "Vende", "ar": "عدد المقاعد", "it": "Posti"}', '{"min": 1, "max": 60}', NULL, false)
ON CONFLICT (key) DO NOTHING;

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types)
SELECT c.id, a.id, false, true, 'range', false, false, 'details', 14, NULL
  FROM catalog.categories c
  JOIN catalog.attribute_definitions a ON a.key = 'seats'
 WHERE c.path IN ('vehicles.cars', 'vehicles.electric_vehicles', 'vehicles.commercial_vehicles')
ON CONFLICT (category_id, attribute_id) DO NOTHING;
