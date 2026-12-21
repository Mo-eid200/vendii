-- 0049: a business adds its employees by their work e-mail, and each one confirms.
--
-- A manager invites a colleague by an address on the company's own domain. VENDII mails a one-time link there;
-- the colleague opens it while signed in to their own VENDII account and accepts. Only then are they on the team,
-- and the work address they proved is kept on their membership. Links last 7 days and can be resent or withdrawn.
CREATE TABLE identity.organization_invites (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  organization_id uuid NOT NULL REFERENCES identity.organizations(id) ON DELETE CASCADE,
  work_email      citext NOT NULL,
  role            text NOT NULL CHECK (role IN ('admin','manager','agent','member')),
  title           text CHECK (title IS NULL OR length(title) <= 80),
  token_hash      bytea NOT NULL UNIQUE,
  invited_by      uuid NOT NULL REFERENCES identity.users(id),
  sent_count      int NOT NULL DEFAULT 1,
  last_sent_at    timestamptz NOT NULL DEFAULT now(),
  expires_at      timestamptz NOT NULL,
  accepted_by     uuid REFERENCES identity.users(id),
  accepted_at     timestamptz,
  revoked_at      timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (accepted_at IS NULL OR revoked_at IS NULL)
);
-- One open invitation per address per business.
CREATE UNIQUE INDEX ux_org_invites_open ON identity.organization_invites (organization_id, work_email)
  WHERE accepted_at IS NULL AND revoked_at IS NULL;

ALTER TABLE identity.organization_members
  ADD COLUMN IF NOT EXISTS work_email citext,
  ADD COLUMN IF NOT EXISTS work_email_verified_at timestamptz;
