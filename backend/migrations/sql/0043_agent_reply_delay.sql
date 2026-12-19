-- Negotiation agents: a reply delay chosen by the owner, and no agent may ever close a deal alone.
--
-- * auto_accept let an agent's "yes" count as its owner's. VENDII's rule is that the person always confirms the
--   price, so the column is switched off everywhere and a CHECK keeps it off.
-- * reply_delay_minutes: how long the agent waits before it answers (0 = right away, up to a day). The seller's agent
--   on a listing and the buyer's hunt carry it into every negotiation they open; a mandate set by hand has its own.
-- * next_step_at: when a waiting agent answers. The worker's negotiation_agents job runs the ones that are due.

UPDATE negotiation.mandates SET auto_accept = false WHERE auto_accept;

ALTER TABLE negotiation.mandates
  ADD CONSTRAINT ck_mandate_owner_confirms CHECK (NOT auto_accept),
  ADD COLUMN IF NOT EXISTS reply_delay_minutes int NOT NULL DEFAULT 0 CHECK (reply_delay_minutes BETWEEN 0 AND 1440),
  ADD COLUMN IF NOT EXISTS next_step_at timestamptz;

CREATE INDEX IF NOT EXISTS ix_mandates_next_step ON negotiation.mandates (next_step_at)
  WHERE next_step_at IS NOT NULL AND status = 'active';

ALTER TABLE negotiation.listing_agents
  ADD COLUMN IF NOT EXISTS reply_delay_minutes int NOT NULL DEFAULT 0 CHECK (reply_delay_minutes BETWEEN 0 AND 1440);

ALTER TABLE negotiation.hunts
  ADD COLUMN IF NOT EXISTS reply_delay_minutes int NOT NULL DEFAULT 0 CHECK (reply_delay_minutes BETWEEN 0 AND 1440);
