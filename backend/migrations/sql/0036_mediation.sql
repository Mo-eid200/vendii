-- Mediation (real estate): a buyer or tenant asks VENDII to stand between them and the seller or landlord (or the
-- broker who lists the home). A VENDII staff member checks the papers, keeps the three-way conversation, and moves
-- the case through its stages until the contract is signed and the keys are handed over. VENDII never holds or moves
-- the money for the property: the fee for the service is the only amount VENDII asks for, and it is set by the admin.

-- What the service costs. A fixed amount for a rental, or by price band for a sale; one live rule per band.
CREATE TABLE listing.mediation_fees (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  country_code  char(2) NOT NULL REFERENCES geo.countries(code),
  transaction   text NOT NULL CHECK (transaction IN ('sale','rent')),
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  min_price     bigint CHECK (min_price >= 0),          -- minor units, inclusive; NULL = from zero
  max_price     bigint CHECK (max_price > 0),           -- minor units, exclusive; NULL = no ceiling
  fee_amount    bigint NOT NULL CHECK (fee_amount >= 0),
  paid_by       text NOT NULL DEFAULT 'buyer' CHECK (paid_by IN ('buyer','seller','split')),
  note          text CHECK (char_length(note) <= 300),  -- shown to people next to the fee
  is_active     boolean NOT NULL DEFAULT true,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_mf_band CHECK (min_price IS NULL OR max_price IS NULL OR max_price > min_price),
  CONSTRAINT ex_mf_band EXCLUDE USING gist (
    country_code WITH =, transaction WITH =, currency WITH =, int8range(min_price, max_price) WITH &&
  ) WHERE (is_active)
);
SELECT core.add_touch_trigger('listing.mediation_fees');

CREATE TABLE listing.mediation_cases (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  code               text NOT NULL UNIQUE CHECK (code ~ '^M[0-9A-Z]{7}$'),
  listing_id         uuid NOT NULL REFERENCES listing.listings(id),
  kind               text NOT NULL CHECK (kind IN ('sale','rent')),
  -- the buyer or tenant who asked
  client_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  client_user_id     uuid NOT NULL REFERENCES identity.users(id),
  -- the seller or landlord, and the broker who manages the listing, when the case was opened
  owner_account_id   uuid NOT NULL REFERENCES identity.accounts(id),
  broker_account_id  uuid REFERENCES identity.accounts(id),
  status             text NOT NULL DEFAULT 'requested'
                     CHECK (status IN ('requested','active','completed','declined','cancelled','expired')),
  stage              text NOT NULL DEFAULT 'intake'
                     CHECK (stage IN ('intake','documents','terms','contract','handover','done')),
  price_amount       bigint,                             -- the listing's price when asked
  price_currency     char(3) REFERENCES geo.currencies(code),
  agreed_amount      bigint CHECK (agreed_amount >= 0),  -- what the two sides agreed, as staff recorded it
  fee_rule_id        uuid REFERENCES listing.mediation_fees(id) ON DELETE SET NULL,
  fee_amount         bigint NOT NULL CHECK (fee_amount >= 0),
  fee_currency       char(3) NOT NULL REFERENCES geo.currencies(code),
  fee_paid_by        text NOT NULL CHECK (fee_paid_by IN ('buyer','seller','split')),
  fee_status         text NOT NULL DEFAULT 'due' CHECK (fee_status IN ('due','paid','waived')),
  fee_reference      text CHECK (char_length(fee_reference) <= 120),
  message            text CHECK (char_length(message) <= 2000),
  assigned_to        uuid REFERENCES identity.users(id),
  respond_by         timestamptz NOT NULL,
  accepted_at        timestamptz,
  closed_at          timestamptz,
  closed_by          text CHECK (closed_by IN ('client','listing','staff','system')),
  close_reason       text CHECK (char_length(close_reason) <= 500),
  client_read_at     timestamptz,
  listing_read_at    timestamptz,
  staff_read_at      timestamptz,
  last_message_at    timestamptz NOT NULL DEFAULT now(),
  documents_purged_at timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_mc_price CHECK ((price_amount IS NULL) = (price_currency IS NULL)),
  CONSTRAINT ck_mc_closed CHECK ((status IN ('completed','declined','cancelled','expired')) = (closed_at IS NOT NULL)),
  CONSTRAINT ck_mc_done CHECK ((status = 'completed') = (stage = 'done'))
);
-- One open case per buyer or tenant per home.
CREATE UNIQUE INDEX ux_mc_open ON listing.mediation_cases (listing_id, client_account_id)
  WHERE status IN ('requested','active');
CREATE INDEX ix_mc_desk ON listing.mediation_cases (status, last_message_at DESC);
CREATE INDEX ix_mc_assigned ON listing.mediation_cases (assigned_to) WHERE status IN ('requested','active');
CREATE INDEX ix_mc_client ON listing.mediation_cases (client_account_id, created_at DESC);
CREATE INDEX ix_mc_owner ON listing.mediation_cases (owner_account_id, created_at DESC);
CREATE INDEX ix_mc_broker ON listing.mediation_cases (broker_account_id, created_at DESC) WHERE broker_account_id IS NOT NULL;
CREATE INDEX ix_mc_purge ON listing.mediation_cases (closed_at) WHERE closed_at IS NOT NULL AND documents_purged_at IS NULL;
SELECT core.add_touch_trigger('listing.mediation_cases');

-- One conversation for the three sides, with the case's own events (accepted, stage moved, fee paid) in line.
CREATE TABLE listing.mediation_messages (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  case_id         uuid NOT NULL REFERENCES listing.mediation_cases(id) ON DELETE CASCADE,
  side            text NOT NULL CHECK (side IN ('client','listing','staff','system')),
  author_user_id  uuid REFERENCES identity.users(id),
  body            text CHECK (char_length(body) BETWEEN 1 AND 4000),
  event           text CHECK (char_length(event) <= 40),
  params          jsonb,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_mm_content CHECK (body IS NOT NULL OR event IS NOT NULL)
);
CREATE INDEX ix_mm_case ON listing.mediation_messages (case_id, created_at, id);

-- Papers any side shares: the three sides see them all. Files are private (purpose 'deal_document').
CREATE TABLE listing.mediation_documents (
  id           uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  case_id      uuid NOT NULL REFERENCES listing.mediation_cases(id) ON DELETE CASCADE,
  asset_id     uuid NOT NULL REFERENCES media.assets(id),
  side         text NOT NULL CHECK (side IN ('client','listing','staff')),
  uploaded_by  uuid NOT NULL REFERENCES identity.users(id),
  label        text NOT NULL CHECK (char_length(label) BETWEEN 1 AND 120),
  removed_at   timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, asset_id)
);
CREATE INDEX ix_md_case ON listing.mediation_documents (case_id, created_at) WHERE removed_at IS NULL;

INSERT INTO admin.settings (key, value, description) VALUES
 ('mediation.enabled', 'true', 'Offer VENDII mediation on property listings for sale and long-term rent (true or false).'),
 ('mediation.response_days', '3', 'Days the seller, landlord or broker has to accept a mediation request (1 to 14).'),
 ('mediation.max_open_cases', '3', 'Open mediation cases one buyer or tenant can have at once (1 to 20).'),
 ('mediation.document_retention_days', '365', 'Days after a mediation case closes before its shared documents are deleted (30 to 3650).')
ON CONFLICT (key) DO NOTHING;

INSERT INTO admin.staff_roles (key, name, permissions) VALUES
  ('mediator', 'Mediator', '{mediation.read,mediation.write,listings.read,users.read}')
ON CONFLICT (key) DO NOTHING;
