-- 0050: a business's internal groups (a department, a branch, a project team).
--
-- Owners and admins make them in the Communications center and pick who is in each from the company's team. VENDII
-- keeps the list and sends it to the business's Q-pip workspace, where each group is a chat that nobody can rename or
-- change the people of from inside the chat. Someone who leaves the company leaves its groups too.
CREATE TABLE identity.organization_groups (
  id              uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  organization_id uuid NOT NULL REFERENCES identity.organizations(id) ON DELETE CASCADE,
  name            text NOT NULL CHECK (length(btrim(name)) BETWEEN 1 AND 120),
  description     text CHECK (description IS NULL OR length(description) <= 500),
  created_by      uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now(),
  archived_at     timestamptz,
  synced_at       timestamptz,
  sync_error      text
);
CREATE UNIQUE INDEX ux_org_groups_name ON identity.organization_groups (organization_id, lower(btrim(name)))
  WHERE archived_at IS NULL;

CREATE TABLE identity.organization_group_members (
  group_id  uuid NOT NULL REFERENCES identity.organization_groups(id) ON DELETE CASCADE,
  user_id   uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  is_admin  boolean NOT NULL DEFAULT false,
  added_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (group_id, user_id)
);
CREATE INDEX ix_org_group_members_user ON identity.organization_group_members (user_id);
