-- =============================================================================
-- VENDII — 0013 Business accounts inside one user account
--  * A person signs up once. From the dashboard they can open a Business account (company data),
--    verify a company e-mail on the company's own domain, invite colleagues and publish under the
--    company name. The personal account keeps working side by side.
--  * Company e-mail verification: a one-time code sent to an address on the company domain
--    (never a free mailbox such as gmail.com). Verified domains add a trust signal.
-- =============================================================================

ALTER TABLE identity.organizations
  ADD COLUMN IF NOT EXISTS business_email      citext,
  ADD COLUMN IF NOT EXISTS email_domain        text,
  ADD COLUMN IF NOT EXISTS domain_verified_at  timestamptz,
  ADD COLUMN IF NOT EXISTS phone               text,
  ADD COLUMN IF NOT EXISTS address             text;

CREATE INDEX IF NOT EXISTS ix_org_domain ON identity.organizations (email_domain) WHERE domain_verified_at IS NOT NULL;

ALTER TABLE identity.otp_challenges DROP CONSTRAINT IF EXISTS otp_challenges_purpose_check;
ALTER TABLE identity.otp_challenges ADD CONSTRAINT otp_challenges_purpose_check CHECK (purpose IN
  ('login','verify_phone','verify_email','reset_password','step_up','verify_business_email'));

-- Which organisation a business-email code belongs to (the code itself stays in otp_challenges).
ALTER TABLE identity.otp_challenges ADD COLUMN IF NOT EXISTS organization_id uuid REFERENCES identity.organizations(id) ON DELETE CASCADE;

-- Feature switch: business accounts can be turned off per environment from the dashboard.
INSERT INTO admin.feature_flags (key, enabled, rules) VALUES ('business_accounts', true, '{}')
ON CONFLICT (key) DO NOTHING;
