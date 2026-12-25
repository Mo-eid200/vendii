-- =============================================================================
-- VENDII — 0061 Stays: a booking platform for hotels, hostels, apartments and every place to stay by the night
--  * A property is a listing for daily rent (homes, villas, rooms, or the new "Hotels and stays" category) with
--    its stay settings: what kind of place it is, stars, check-in and check-out times, instant booking or on
--    request, card or pay at the property, the cancellation policy, discounts for longer stays, cleaning fee,
--    city tax, the house rules (children, pets, smoking, parties, quiet hours) and its facilities.
--  * A property has room types. Each room type is a number of identical rooms (a hotel's 12 doubles, a hostel's
--    30 dorm beds, or a single apartment), with its guests, beds, size, nightly price (and weekend price), extra
--    guest fee, minimum stay, breakfast, and an optional non-refundable rate at a discount.
--  * Seasonal prices, minimum stays and closed dates per room type and date range; rooms can be taken out by hand.
--  * A reservation holds a number of rooms of one room type for a set of nights. Availability is counted per
--    night (rooms of the type, less rooms held by reservations and blocks); booking locks the room type so two
--    guests can never take the last room at once.
--  * Card payments run in test mode until a payment provider is set up. The money of every reservation goes to
--    the shared payments ledger (booking.payouts, source 'stay').
--  * Guests review the place after their stay, with scores for cleanliness, comfort, location, facilities, staff
--    and value; hosts review the guest. Double-blind like the other reviews.
-- =============================================================================

CREATE TABLE booking.stay_properties (
  listing_id           uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  enabled              boolean NOT NULL DEFAULT true,
  property_type        text NOT NULL DEFAULT 'apartment'
                       CHECK (property_type IN ('hotel', 'hostel', 'apartment', 'aparthotel', 'guesthouse', 'bnb',
                                                'villa', 'resort', 'motel', 'holiday_home', 'room', 'camping', 'other')),
  stars                smallint CHECK (stars BETWEEN 1 AND 5),
  check_in_from        time NOT NULL DEFAULT '14:00',
  check_in_until       time,
  check_out_until      time NOT NULL DEFAULT '11:00',
  instant_book         boolean NOT NULL DEFAULT true,
  respond_hours        smallint NOT NULL DEFAULT 24 CHECK (respond_hours BETWEEN 1 AND 72),
  payment_methods      text[] NOT NULL DEFAULT '{card}'
                       CHECK (cardinality(payment_methods) BETWEEN 1 AND 2 AND payment_methods <@ ARRAY['card', 'cash']::text[]),
  cancellation         text NOT NULL DEFAULT 'moderate' CHECK (cancellation IN ('flexible', 'moderate', 'strict')),
  notice_days          smallint NOT NULL DEFAULT 0 CHECK (notice_days BETWEEN 0 AND 60),
  horizon_days         smallint NOT NULL DEFAULT 365 CHECK (horizon_days BETWEEN 30 AND 730),
  weekly_discount_pct  smallint NOT NULL DEFAULT 0 CHECK (weekly_discount_pct BETWEEN 0 AND 90),
  monthly_discount_pct smallint NOT NULL DEFAULT 0 CHECK (monthly_discount_pct BETWEEN 0 AND 90),
  cleaning_fee         bigint CHECK (cleaning_fee BETWEEN 0 AND 100000000),         -- per room, once a stay
  city_tax             bigint CHECK (city_tax BETWEEN 0 AND 10000000),
  city_tax_basis       text NOT NULL DEFAULT 'person_night' CHECK (city_tax_basis IN ('person_night', 'room_night', 'stay')),
  deposit_amount       bigint CHECK (deposit_amount BETWEEN 0 AND 10000000000),     -- damage deposit, at the property
  children_allowed     boolean NOT NULL DEFAULT true,
  min_checkin_age      smallint NOT NULL DEFAULT 18 CHECK (min_checkin_age BETWEEN 16 AND 30),
  pets                 text NOT NULL DEFAULT 'no' CHECK (pets IN ('no', 'yes', 'on_request')),
  pet_fee              bigint CHECK (pet_fee BETWEEN 0 AND 100000000),
  smoking              boolean NOT NULL DEFAULT false,
  parties              boolean NOT NULL DEFAULT false,
  quiet_from           time,
  quiet_until          time,
  amenities            text[] NOT NULL DEFAULT '{}',
  languages            text[] NOT NULL DEFAULT '{}',
  rules                text CHECK (char_length(rules) <= 2000),
  ical_token           text UNIQUE CHECK (char_length(ical_token) BETWEEN 24 AND 64),
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  CHECK (check_in_until IS NULL OR check_in_until <> check_in_from)
);
SELECT core.add_touch_trigger('booking.stay_properties');
CREATE INDEX ix_stay_properties_type ON booking.stay_properties (property_type) WHERE enabled;

CREATE TABLE booking.stay_room_types (
  id                  uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id          uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  name                text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 120),
  kind                text NOT NULL DEFAULT 'room'
                      CHECK (kind IN ('room', 'suite', 'private_room', 'dorm_bed', 'studio', 'apartment', 'entire_place', 'villa')),
  inventory           smallint NOT NULL DEFAULT 1 CHECK (inventory BETWEEN 1 AND 1000),
  max_adults          smallint NOT NULL DEFAULT 2 CHECK (max_adults BETWEEN 1 AND 30),
  max_children        smallint NOT NULL DEFAULT 0 CHECK (max_children BETWEEN 0 AND 20),
  included_guests     smallint NOT NULL DEFAULT 2 CHECK (included_guests BETWEEN 1 AND 30),
  beds                jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(beds) = 'array'),
  size_m2             integer CHECK (size_m2 BETWEEN 1 AND 10000),
  base_price          bigint NOT NULL CHECK (base_price BETWEEN 0 AND 100000000),   -- a night, minor units
  weekend_price       bigint CHECK (weekend_price BETWEEN 0 AND 100000000),         -- Friday and Saturday nights
  extra_guest_fee     bigint CHECK (extra_guest_fee BETWEEN 0 AND 10000000),        -- a night, each adult over included
  child_fee           bigint CHECK (child_fee BETWEEN 0 AND 10000000),              -- a night, each child
  min_nights          smallint NOT NULL DEFAULT 1 CHECK (min_nights BETWEEN 1 AND 365),
  max_nights          smallint CHECK (max_nights BETWEEN 1 AND 365),
  nonref_discount_pct smallint CHECK (nonref_discount_pct BETWEEN 1 AND 90),       -- NULL: no non-refundable rate
  breakfast           text NOT NULL DEFAULT 'none' CHECK (breakfast IN ('none', 'included', 'optional')),
  breakfast_price     bigint CHECK (breakfast_price BETWEEN 0 AND 10000000),        -- a guest, a night
  amenities           text[] NOT NULL DEFAULT '{}',
  photo_ids           uuid[] NOT NULL DEFAULT '{}',
  description         text CHECK (char_length(description) <= 2000),
  active              boolean NOT NULL DEFAULT true,
  sort_order          smallint NOT NULL DEFAULT 0,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  CHECK (max_nights IS NULL OR max_nights >= min_nights),
  CHECK (breakfast <> 'optional' OR breakfast_price IS NOT NULL)
);
SELECT core.add_touch_trigger('booking.stay_room_types');
CREATE INDEX ix_stay_room_types ON booking.stay_room_types (listing_id, sort_order);

-- Prices and rules for a stretch of dates: a season's price, a longer minimum stay, or nights closed to sale.
CREATE TABLE booking.stay_rates (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  room_type_id      uuid NOT NULL REFERENCES booking.stay_room_types(id) ON DELETE CASCADE,
  days              daterange NOT NULL CHECK (NOT isempty(days) AND lower_inc(days) AND NOT upper_inc(days)
                                              AND NOT lower_inf(days) AND NOT upper_inf(days)),
  price             bigint CHECK (price BETWEEN 0 AND 100000000),
  min_nights        smallint CHECK (min_nights BETWEEN 1 AND 365),
  closed            boolean NOT NULL DEFAULT false,
  closed_to_arrival boolean NOT NULL DEFAULT false,
  created_at        timestamptz NOT NULL DEFAULT now(),
  CHECK (price IS NOT NULL OR min_nights IS NOT NULL OR closed OR closed_to_arrival),
  CONSTRAINT ex_stay_rates_overlap EXCLUDE USING gist (room_type_id WITH =, days WITH &&)
);

-- Rooms taken out of sale for some nights (repairs, own use, sold elsewhere).
CREATE TABLE booking.stay_blocks (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  room_type_id  uuid NOT NULL REFERENCES booking.stay_room_types(id) ON DELETE CASCADE,
  days          daterange NOT NULL CHECK (NOT isempty(days) AND lower_inc(days) AND NOT upper_inc(days)
                                          AND NOT lower_inf(days) AND NOT upper_inf(days)),
  rooms         smallint NOT NULL DEFAULT 1 CHECK (rooms BETWEEN 1 AND 1000),
  reason        text CHECK (char_length(reason) <= 200),
  created_by    uuid REFERENCES identity.users(id),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_stay_blocks ON booking.stay_blocks USING gist (room_type_id, days);

CREATE TABLE booking.stay_reservations (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code              text NOT NULL UNIQUE,
  listing_id        uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  room_type_id      uuid NOT NULL REFERENCES booking.stay_room_types(id),
  rooms             smallint NOT NULL DEFAULT 1 CHECK (rooms BETWEEN 1 AND 50),
  host_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  guest_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  guest_user_id     uuid REFERENCES identity.users(id),
  stay              daterange NOT NULL CHECK (NOT isempty(stay) AND lower_inc(stay) AND NOT upper_inc(stay)
                                              AND NOT lower_inf(stay) AND NOT upper_inf(stay)),
  nights            smallint NOT NULL CHECK (nights BETWEEN 1 AND 365),
  adults            smallint NOT NULL CHECK (adults BETWEEN 1 AND 300),
  children          smallint NOT NULL DEFAULT 0 CHECK (children BETWEEN 0 AND 200),
  rate_plan         text NOT NULL DEFAULT 'standard' CHECK (rate_plan IN ('standard', 'non_refundable')),
  breakfast         boolean NOT NULL DEFAULT false,
  quote             jsonb NOT NULL,
  currency          char(3) NOT NULL,
  total             bigint NOT NULL CHECK (total >= 0),
  pay_at_property   bigint NOT NULL DEFAULT 0 CHECK (pay_at_property >= 0),  -- city tax and the like, paid there
  payment_method    text NOT NULL CHECK (payment_method IN ('card', 'cash')),
  payment_status    text NOT NULL DEFAULT 'unpaid' CHECK (payment_status IN ('unpaid', 'paid', 'refunded', 'partly_refunded')),
  paid_test         boolean NOT NULL DEFAULT false,
  paid_at           timestamptz,
  refund_amount     bigint NOT NULL DEFAULT 0 CHECK (refund_amount >= 0),
  kept_amount       bigint NOT NULL DEFAULT 0 CHECK (kept_amount >= 0),        -- what a cancelled stay still costs
  platform_fee      bigint NOT NULL DEFAULT 0 CHECK (platform_fee >= 0),
  status            text NOT NULL CHECK (status IN ('requested', 'awaiting_payment', 'confirmed', 'checked_in', 'completed',
                                                   'declined', 'cancelled', 'expired', 'no_show')),
  respond_by        timestamptz,
  payment_by        timestamptz,
  guest_name        text CHECK (char_length(guest_name) <= 120),
  arrival_time      time,
  special_requests  text CHECK (char_length(special_requests) <= 1000),
  cancelled_by      text CHECK (cancelled_by IN ('guest', 'host', 'platform')),
  closed_reason     text CHECK (char_length(closed_reason) <= 500),
  checked_in_at     timestamptz,
  reminder_at       timestamptz,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('booking.stay_reservations');
CREATE INDEX ix_stay_res_room ON booking.stay_reservations USING gist (room_type_id, stay)
  WHERE status IN ('awaiting_payment', 'confirmed', 'checked_in');
CREATE INDEX ix_stay_res_listing ON booking.stay_reservations (listing_id, lower(stay));
CREATE INDEX ix_stay_res_guest ON booking.stay_reservations (guest_account_id, created_at DESC);
CREATE INDEX ix_stay_res_host ON booking.stay_reservations (host_account_id, lower(stay));
CREATE INDEX ix_stay_res_open ON booking.stay_reservations (status)
  WHERE status IN ('requested', 'awaiting_payment', 'confirmed', 'checked_in');

-- Hotels, hostels and other places to stay as a kind of company, next to car rental companies and agencies.
ALTER TABLE identity.organizations DROP CONSTRAINT IF EXISTS organizations_kind_check;
ALTER TABLE identity.organizations ADD CONSTRAINT organizations_kind_check CHECK (kind IN
  ('business', 'real_estate_agency', 'developer', 'dealership', 'car_rental', 'hospitality', 'store',
   'property_manager', 'service_provider', 'other'));

-- Reviews after a stay.
ALTER TABLE reputation.reviews ADD COLUMN stay_reservation_id uuid REFERENCES booking.stay_reservations(id) ON DELETE CASCADE;
ALTER TABLE reputation.reviews DROP CONSTRAINT reviews_one_subject;
ALTER TABLE reputation.reviews ADD CONSTRAINT reviews_one_subject
  CHECK (num_nonnulls(deal_id, booking_id, appointment_id, car_rental_id, stay_reservation_id) = 1);
DROP INDEX IF EXISTS reputation.ux_review_once;
CREATE UNIQUE INDEX ux_review_once ON reputation.reviews
  (coalesce(deal_id, booking_id, appointment_id, car_rental_id, stay_reservation_id), reviewer_account_id, subject_role);

-- Hotels, hostels and guesthouses get their own place in the catalogue, next to homes. Homes, villas and rooms for
-- daily rent stay in their categories and become Stays properties too. Schemas are recompiled by `vendii migrate`.
INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT 'real_estate', p.id, 'hospitality', 'real_estate.hospitality', 2,
       '{"en": "Hotels and stays", "sq": "Hotele dhe akomodime", "ar": "فنادق وأماكن إقامة", "it": "Hotel e strutture ricettive"}',
       'bed-double', true, 4
  FROM catalog.categories p WHERE p.path = 'real_estate'
ON CONFLICT (path) DO NOTHING;

INSERT INTO catalog.category_transaction_types (category_id, transaction_type, workflow_key)
SELECT c.id, 'rent_short', 'short_term_stay' FROM catalog.categories c WHERE c.path = 'real_estate.hospitality'
ON CONFLICT DO NOTHING;

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types)
SELECT c.id, a.id, false, true, x.widget, x.srch, false, x.grp, x.sort, NULL
  FROM (VALUES ('amenities', 'multi_select', true, 'features', 1), ('has_parking', 'toggle', false, 'features', 2),
               ('views', 'multi_select', true, 'features', 3)) AS x(attr, widget, srch, grp, sort)
  JOIN catalog.attribute_definitions a ON a.key = x.attr
  JOIN catalog.categories c ON c.path = 'real_estate.hospitality'
ON CONFLICT (category_id, attribute_id) DO NOTHING;

INSERT INTO admin.settings (key, value, description) VALUES
 ('stays.platform_fee_pct', '12', 'VENDII''s share of each stay, in percent of the stay price (0 to 50). Recorded on every reservation; card payments keep it before paying the property.'),
 ('stays.payment_minutes', '30', 'Minutes a guest has to pay by card after an instant booking or an accepted request, before the rooms are released (10 to 1440).'),
 ('stays.max_rooms', '10', 'Rooms one guest can book in one reservation (1 to 50).')
ON CONFLICT (key) DO NOTHING;
