-- =============================================================================
-- 0027 — invoices and credit notes; every email we send is logged, bounces and complaints are suppressed
-- =============================================================================

-- Who the invoice is made out to (falls back to the account's name, and an organisation's legal name / NIPT).
CREATE TABLE IF NOT EXISTS payment.billing_profiles (
  account_id    uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  legal_name    text CHECK (legal_name IS NULL OR length(legal_name) <= 200),
  vat_number    text CHECK (vat_number IS NULL OR length(vat_number) <= 40),   -- NIPT in Albania
  address       text CHECK (address IS NULL OR length(address) <= 300),
  city          text CHECK (city IS NULL OR length(city) <= 100),
  country_code  char(2) REFERENCES geo.countries(code),
  email         citext CHECK (email IS NULL OR length(email) <= 254),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('payment.billing_profiles');

-- Gapless numbers per series and year: VND-2026-000001 (invoices), VCN-2026-000001 (credit notes).
CREATE TABLE IF NOT EXISTS payment.invoice_counters (
  series  text NOT NULL,
  year    int  NOT NULL,
  last    int  NOT NULL DEFAULT 0,
  PRIMARY KEY (series, year)
);

CREATE TABLE IF NOT EXISTS payment.invoices (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  number        text NOT NULL UNIQUE,
  kind          text NOT NULL CHECK (kind IN ('invoice', 'credit_note')),
  credit_for    uuid REFERENCES payment.invoices(id),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id),
  payment_id    uuid NOT NULL REFERENCES payment.payments(id),
  ref_type      text NOT NULL,              -- ad_order, marketing_order, subscription
  ref_id        uuid NOT NULL,
  ref_code      text,                       -- the order's public code (P-…, MK-…)
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  lines         jsonb NOT NULL,             -- [{description, quantity, amount}] amounts in minor units
  subtotal      bigint NOT NULL,            -- sum of lines
  discount      bigint NOT NULL DEFAULT 0,
  net           bigint NOT NULL,            -- taxable amount (without VAT)
  vat_pct       numeric(5,2) NOT NULL DEFAULT 0,
  vat_amount    bigint NOT NULL DEFAULT 0,
  total         bigint NOT NULL,            -- what was paid (or credited)
  seller        jsonb NOT NULL,             -- snapshot: name, NIPT, address, email
  buyer         jsonb NOT NULL,             -- snapshot: name, NIPT, address, email
  provider      text NOT NULL,
  test          boolean NOT NULL DEFAULT false,
  issued_at     timestamptz NOT NULL DEFAULT now(),
  emailed_at    timestamptz,
  UNIQUE (payment_id, kind)
);
CREATE INDEX IF NOT EXISTS ix_invoices_account ON payment.invoices (account_id, issued_at DESC);
CREATE INDEX IF NOT EXISTS ix_invoices_issued ON payment.invoices (issued_at DESC);

INSERT INTO admin.settings (key, value, description) VALUES
 ('billing.vat_pct', '20', 'VAT rate inside the prices, in percent (Albania: 20). Invoices show it split out. Set 0 while the company is not VAT-registered.'),
 ('billing.invoice_series', '"VND"', 'Prefix of invoice numbers (VND-2026-000001). Credit notes use the series with CN (VCN-…).'),
 ('billing.seller_email', '"billing@vendii.net"', 'Email printed on invoices for billing questions.')
ON CONFLICT (key) DO NOTHING;

-- Every email we send, with what became of it (Resend delivery webhooks).
CREATE TABLE IF NOT EXISTS notify.email_log (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  to_email      citext NOT NULL,
  subject       text NOT NULL,
  kind          text,                       -- template / tag
  provider_id   text UNIQUE,                -- Resend email id
  status        text NOT NULL DEFAULT 'sent'
                CHECK (status IN ('sent', 'delivered', 'delayed', 'bounced', 'complained', 'failed', 'suppressed')),
  error         text,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_email_log_created ON notify.email_log (created_at DESC);
CREATE INDEX IF NOT EXISTS ix_email_log_to ON notify.email_log (to_email, created_at DESC);
SELECT core.add_touch_trigger('notify.email_log');

-- Addresses that bounced for good or marked us as spam: we stop writing to them (sign-in codes still go).
CREATE TABLE IF NOT EXISTS notify.email_suppressions (
  email       citext PRIMARY KEY,
  reason      text NOT NULL CHECK (reason IN ('bounced', 'complained', 'manual')),
  detail      text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

-- Keep the log a reasonable size.
INSERT INTO admin.settings (key, value, description) VALUES
 ('notify.email_log_days', '180', 'How many days the email log keeps sent messages.')
ON CONFLICT (key) DO NOTHING;
