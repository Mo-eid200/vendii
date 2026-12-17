-- Renting real estate on VENDII: booking requests for daily and monthly stays, applications for yearly leases.
--
-- A short stay (by the night) or a monthly stay is a booking request: the guest picks the dates, the owner (or the
-- broker managing the listing) accepts or declines it within a set time, and an accepted stay blocks those dates.
-- Two accepted stays of one listing never overlap (the database refuses it); the owner can also block dates by hand
-- and publish the calendar as an iCal feed for other booking sites. A yearly lease is an application: the tenant
-- usually views the home first, then applies with a few documents; the owner shortlists, declines or approves with
-- the lease terms, and the tenant agrees to them. The signed contract itself is made between the two of them.
--
-- No money moves through VENDII here: prices are estimates from the listing until online payment exists, and the
-- guest pays the owner as they agree. Application documents are private files, visible only to the applicant and
-- the owner's side, and are deleted a set number of days after the application closes.

CREATE TABLE IF NOT EXISTS listing.rental_terms (
  listing_id      uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  mode            text NOT NULL CHECK (mode IN ('daily', 'monthly', 'yearly')),
  enabled         boolean NOT NULL DEFAULT true,
  min_stay        smallint NOT NULL DEFAULT 1 CHECK (min_stay BETWEEN 1 AND 365),  -- nights, or months
  max_stay        smallint CHECK (max_stay BETWEEN 1 AND 365),
  max_guests      smallint CHECK (max_guests BETWEEN 1 AND 50),
  check_in_from   time,
  check_out_until time,
  cleaning_fee    bigint CHECK (cleaning_fee BETWEEN 0 AND 100000000),     -- minor units, the listing's currency
  deposit_amount  bigint CHECK (deposit_amount BETWEEN 0 AND 10000000000),
  notice_days     smallint NOT NULL DEFAULT 1 CHECK (notice_days BETWEEN 0 AND 90),
  horizon_days    smallint NOT NULL DEFAULT 365 CHECK (horizon_days BETWEEN 30 AND 730),
  house_rules     text CHECK (char_length(house_rules) <= 2000),
  require_viewing boolean NOT NULL DEFAULT true,
  documents       text[] NOT NULL DEFAULT '{}'
                  CHECK (documents <@ ARRAY['id', 'income', 'employment', 'references', 'guarantor']::text[]),
  ical_token      text UNIQUE CHECK (char_length(ical_token) BETWEEN 24 AND 64),
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (max_stay IS NULL OR max_stay >= min_stay)
);
SELECT core.add_touch_trigger('listing.rental_terms');

CREATE TABLE IF NOT EXISTS listing.blocked_dates (
  id          uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id  uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  days        daterange NOT NULL CHECK (NOT isempty(days) AND lower_inc(days) AND NOT upper_inc(days)
                                        AND NOT lower_inf(days) AND NOT upper_inf(days)),
  note        text CHECK (char_length(note) <= 200),
  created_by  uuid REFERENCES identity.accounts(id),
  created_at  timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ex_blocked_overlap EXCLUDE USING gist (listing_id WITH =, days WITH &&)
);

CREATE TABLE IF NOT EXISTS listing.stay_bookings (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code             text NOT NULL UNIQUE CHECK (code ~ '^B[0-9A-Z]{7}$'),
  listing_id       uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  mode             text NOT NULL CHECK (mode IN ('daily', 'monthly')),
  guest_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  host_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  stay             daterange NOT NULL CHECK (NOT isempty(stay) AND lower_inc(stay) AND NOT upper_inc(stay)
                                             AND NOT lower_inf(stay) AND NOT upper_inf(stay)),
  units            smallint NOT NULL CHECK (units BETWEEN 1 AND 365),        -- nights, or months
  guests           smallint NOT NULL DEFAULT 1 CHECK (guests BETWEEN 1 AND 50),
  price_amount     bigint,                                                   -- the listing's price when asked
  price_currency   char(3),
  price_period     text,
  cleaning_fee     bigint,
  estimate_amount  bigint,                                                   -- what the stay comes to, roughly
  message          text CHECK (char_length(message) <= 1000),
  status           text NOT NULL DEFAULT 'requested'
                   CHECK (status IN ('requested', 'accepted', 'declined', 'cancelled', 'expired', 'completed')),
  respond_by       timestamptz NOT NULL,
  responded_at     timestamptz,
  decline_reason   text CHECK (char_length(decline_reason) <= 500),
  cancel_reason    text CHECK (char_length(cancel_reason) <= 500),
  cancelled_by     uuid REFERENCES identity.accounts(id),
  closed_reason    text CHECK (closed_reason IN ('dates_taken', 'listing_closed', 'no_answer', 'stay_started')),
  reminder_sent_at timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ex_stay_accepted_overlap EXCLUDE USING gist (listing_id WITH =, stay WITH &&) WHERE (status = 'accepted')
);
SELECT core.add_touch_trigger('listing.stay_bookings');
CREATE UNIQUE INDEX IF NOT EXISTS ux_stay_open_request ON listing.stay_bookings (listing_id, guest_account_id)
  WHERE status = 'requested';
CREATE INDEX IF NOT EXISTS ix_stay_guest ON listing.stay_bookings (guest_account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_stay_listing ON listing.stay_bookings (listing_id, status, lower(stay));
CREATE INDEX IF NOT EXISTS ix_stay_due ON listing.stay_bookings (respond_by) WHERE status = 'requested';

CREATE TABLE IF NOT EXISTS listing.rental_applications (
  id                   uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code                 text NOT NULL UNIQUE CHECK (code ~ '^R[0-9A-Z]{7}$'),
  listing_id           uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  applicant_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  host_account_id      uuid NOT NULL REFERENCES identity.accounts(id),
  viewing_id           uuid REFERENCES scheduling.appointments(id) ON DELETE SET NULL,
  move_in              date NOT NULL,
  term_months          smallint NOT NULL CHECK (term_months BETWEEN 1 AND 120),
  occupants            smallint NOT NULL DEFAULT 1 CHECK (occupants BETWEEN 1 AND 50),
  pets                 boolean NOT NULL DEFAULT false,
  employment           text CHECK (char_length(employment) <= 200),
  monthly_income       bigint CHECK (monthly_income BETWEEN 0 AND 100000000000),
  income_currency      char(3),
  message              text CHECK (char_length(message) <= 2000),
  documents            jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(documents) = 'array'),
  status               text NOT NULL DEFAULT 'submitted'
                       CHECK (status IN ('submitted', 'shortlisted', 'approved', 'agreed', 'declined', 'withdrawn')),
  decline_reason       text CHECK (char_length(decline_reason) <= 500),
  closed_reason        text CHECK (closed_reason IN ('let_to_other', 'listing_closed')),
  lease                jsonb CHECK (lease IS NULL OR jsonb_typeof(lease) = 'object'),
  decided_at           timestamptz,
  agreed_at            timestamptz,
  closed_at            timestamptz,
  documents_purged_at  timestamptz,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  CHECK ((monthly_income IS NULL) = (income_currency IS NULL))
);
SELECT core.add_touch_trigger('listing.rental_applications');
CREATE UNIQUE INDEX IF NOT EXISTS ux_application_open ON listing.rental_applications (listing_id, applicant_account_id)
  WHERE status IN ('submitted', 'shortlisted', 'approved');
CREATE INDEX IF NOT EXISTS ix_application_applicant ON listing.rental_applications (applicant_account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_application_listing ON listing.rental_applications (listing_id, status, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_application_purge ON listing.rental_applications (closed_at)
  WHERE closed_at IS NOT NULL AND documents_purged_at IS NULL;

INSERT INTO admin.settings (key, value, description) VALUES
 ('rentals.response_hours', '24', 'Hours an owner has to answer a booking request before it lapses (2 to 168).'),
 ('rentals.max_open_requests', '5', 'Open booking requests one guest can have at once, across all listings (1 to 50).'),
 ('rentals.max_open_applications', '5', 'Open lease applications one tenant can have at once (1 to 50).'),
 ('rentals.document_retention_days', '30', 'Days after an application closes before its documents are deleted (7 to 365).')
ON CONFLICT (key) DO NOTHING;
