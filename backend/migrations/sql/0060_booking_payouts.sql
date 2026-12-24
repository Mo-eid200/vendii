-- =============================================================================
-- VENDII — 0060 One payments ledger for bookings (car rentals now, Stays next)
--  * One row per booking that moves money: what the customer paid, the payment gateway's fee, VENDII's fee
--    (on top of the gateway's), and what the merchant gets. A card booking is held until the service is over and
--    its problem window has passed, then falls due and is paid out a set number of working days later (10 by
--    default). A cash booking was paid to the merchant at the counter, so VENDII's fee is what the merchant owes.
--  * Staff record the payout (or the fee received) with a reference; nothing here moves money by itself.
-- =============================================================================

CREATE TABLE booking.payouts (
  id                  uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  source              text NOT NULL CHECK (source IN ('car_rental', 'stay')),
  source_id           uuid NOT NULL,
  code                text NOT NULL,
  merchant_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  customer_account_id uuid REFERENCES identity.accounts(id),
  listing_id          uuid REFERENCES listing.listings(id),
  title               text NOT NULL DEFAULT '',
  country_code        char(2) REFERENCES geo.countries(code),
  service_period      tstzrange,
  method              text NOT NULL CHECK (method IN ('card', 'cash')),
  currency            char(3) NOT NULL REFERENCES geo.currencies(code),
  booked              bigint NOT NULL DEFAULT 0 CHECK (booked >= 0),     -- the booking's price
  refunded            bigint NOT NULL DEFAULT 0 CHECK (refunded >= 0),   -- given back to the customer
  gross               bigint NOT NULL DEFAULT 0 CHECK (gross >= 0),      -- kept: booked - refunded
  gateway_fee         bigint NOT NULL DEFAULT 0 CHECK (gateway_fee >= 0),
  platform_fee        bigint NOT NULL DEFAULT 0 CHECK (platform_fee >= 0),
  net                 bigint NOT NULL DEFAULT 0,                         -- card: to the merchant; cash: minus the fee owed
  platform_fee_pct    numeric(5,2) NOT NULL DEFAULT 0,
  gateway_fee_bps     int NOT NULL DEFAULT 0,
  gateway_fee_fixed   bigint NOT NULL DEFAULT 0,
  test                boolean NOT NULL DEFAULT false,                    -- card in test mode: no money moved
  status              text NOT NULL CHECK (status IN ('pending', 'held', 'due', 'paid', 'owed', 'settled', 'cancelled')),
  due_on              date,
  paid_at             timestamptz,
  reference           text CHECK (char_length(reference) <= 200),
  note                text CHECK (char_length(note) <= 2000),
  notified_at         timestamptz,
  due_notified_at     timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source, source_id)
);
CREATE INDEX ix_payouts_merchant ON booking.payouts (merchant_account_id, created_at DESC);
CREATE INDEX ix_payouts_due ON booking.payouts (status, due_on) WHERE status IN ('due', 'owed');
SELECT core.add_touch_trigger('booking.payouts');

INSERT INTO admin.settings (key, value, description) VALUES
 ('payments.gateway_fee_bps', '290', 'The payment gateway''s share of a card payment, in basis points (290 = 2.90%). Shown to merchants and taken from their payout, beside VENDII''s own fee.'),
 ('payments.gateway_fee_fixed', '30', 'The gateway''s fixed charge per card payment, in minor units of the payment''s currency (30 = 0.30).'),
 ('payments.payout_business_days', '10', 'Working days (Monday to Friday) after a booking is over and its problem window has passed before the merchant is paid (1 to 30).')
ON CONFLICT (key) DO NOTHING;
