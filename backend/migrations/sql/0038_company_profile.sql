-- 0038 — Companies, part 2: people follow a company's page and hear when it posts a new listing or job.
--
-- A follow always belongs to the person's own account (never to a business they are acting for), so it stays
-- theirs whichever company they work at. Following is public in count only: the page shows how many follow it,
-- never who.

CREATE TABLE IF NOT EXISTS identity.follows (
  follower_account_id uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  account_id          uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  notify              boolean NOT NULL DEFAULT true,   -- new listings and jobs from this page reach the follower
  created_at          timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (follower_account_id, account_id),
  CONSTRAINT follows_not_self CHECK (follower_account_id <> account_id)
);

-- The page's follower count and the fan-out when it posts read by the followed account.
CREATE INDEX IF NOT EXISTS ix_follows_account ON identity.follows (account_id, created_at DESC);

-- Fan-out skips a follower who already heard from the same page today; this keeps that check an index lookup.
CREATE INDEX IF NOT EXISTS ix_notif_follow_source ON notify.notifications (account_id, kind, ((params->>'account_id')), created_at DESC)
  WHERE kind IN ('followed_new_listing', 'followed_new_job');
