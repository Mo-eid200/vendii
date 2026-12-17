-- Real estate agencies: listing feeds kept in sync, a leads board, and the team on the agency page.
--
-- Feeds: an agency gives the address of an XML or CSV file it already publishes for other portals. A worker reads it
-- on a schedule and creates, updates, pauses and resumes the agency's listings so they match the file. Each line of
-- the file is remembered by its own id (feed_items), so a listing is never duplicated and never changes owner. Photos
-- are copied by the media importer first and attached once they are in, then the listing goes live when the agency
-- asked for that. A file that suddenly shrinks by more than half pauses nothing: it is almost always a broken export.
--
-- Leads: every buyer who wrote about a listing or asked for a viewing is a lead. The conversations and viewings stay
-- where they are; listing.leads only keeps what the agency adds on top: the stage, who on the team owns it, a note.
--
-- Team: members choose to show on the agency's public page; a listing can name the agent who handles it.

CREATE TABLE IF NOT EXISTS listing.feeds (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id         uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  created_by_user_id uuid NOT NULL REFERENCES identity.users(id),
  name               text NOT NULL CHECK (char_length(name) BETWEEN 1 AND 80),
  url                text NOT NULL CHECK (url ~ '^https?://' AND char_length(url) <= 1000),
  format             text NOT NULL DEFAULT 'auto' CHECK (format IN ('auto', 'xml', 'csv')),
  status             text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'failing')),
  interval_hours     smallint NOT NULL DEFAULT 12 CHECK (interval_hours IN (6, 12, 24)),
  auto_publish       boolean NOT NULL DEFAULT true,
  on_missing         text NOT NULL DEFAULT 'pause' CHECK (on_missing IN ('pause', 'keep')),
  next_run_at        timestamptz NOT NULL DEFAULT now(),
  run_requested      boolean NOT NULL DEFAULT false,
  locked_until       timestamptz,
  last_run_at        timestamptz,
  last_ok_at         timestamptz,
  failures           smallint NOT NULL DEFAULT 0,
  last_error         text CHECK (char_length(last_error) <= 300),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_feeds_url ON listing.feeds (account_id, url);
CREATE INDEX IF NOT EXISTS ix_feeds_due ON listing.feeds (next_run_at) WHERE status IN ('active', 'failing');
SELECT core.add_touch_trigger('listing.feeds');

CREATE TABLE IF NOT EXISTS listing.feed_items (
  feed_id          uuid NOT NULL REFERENCES listing.feeds(id) ON DELETE CASCADE,
  external_id      text NOT NULL CHECK (char_length(external_id) BETWEEN 1 AND 100),
  listing_id       uuid REFERENCES listing.listings(id) ON DELETE SET NULL,
  content_hash     text,
  images_hash      text,
  pending_assets   uuid[] NOT NULL DEFAULT '{}',
  publish_wanted   boolean NOT NULL DEFAULT false,
  removed_by_feed  boolean NOT NULL DEFAULT false,
  last_seen_at     timestamptz NOT NULL DEFAULT now(),
  error_code       text CHECK (char_length(error_code) <= 60),
  error_detail     text CHECK (char_length(error_detail) <= 300),
  PRIMARY KEY (feed_id, external_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_feed_items_listing ON listing.feed_items (listing_id) WHERE listing_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_feed_items_pending ON listing.feed_items (feed_id) WHERE cardinality(pending_assets) > 0;

CREATE TABLE IF NOT EXISTS listing.feed_runs (
  id           uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  feed_id      uuid NOT NULL REFERENCES listing.feeds(id) ON DELETE CASCADE,
  trigger      text NOT NULL DEFAULT 'schedule' CHECK (trigger IN ('schedule', 'manual')),
  status       text NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'ok', 'partial', 'failed')),
  started_at   timestamptz NOT NULL DEFAULT now(),
  finished_at  timestamptz,
  items        int NOT NULL DEFAULT 0,
  created      int NOT NULL DEFAULT 0,
  updated      int NOT NULL DEFAULT 0,
  unchanged    int NOT NULL DEFAULT 0,
  removed      int NOT NULL DEFAULT 0,
  failed       int NOT NULL DEFAULT 0,
  error        text CHECK (char_length(error) <= 300),
  errors       jsonb NOT NULL DEFAULT '[]'::jsonb
);
CREATE INDEX IF NOT EXISTS ix_feed_runs_feed ON listing.feed_runs (feed_id, started_at DESC);

CREATE TABLE IF NOT EXISTS listing.leads (
  account_id        uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  source            text NOT NULL CHECK (source IN ('conversation', 'viewing')),
  source_id         uuid NOT NULL,
  stage             text NOT NULL DEFAULT 'new'
                    CHECK (stage IN ('new', 'contacted', 'viewing', 'offer', 'won', 'lost')),
  assignee_user_id  uuid REFERENCES identity.users(id),
  note              text CHECK (char_length(note) <= 1000),
  updated_by        uuid REFERENCES identity.users(id),
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, source, source_id)
);
CREATE INDEX IF NOT EXISTS ix_leads_assignee ON listing.leads (account_id, assignee_user_id);
SELECT core.add_touch_trigger('listing.leads');

ALTER TABLE identity.organization_members
  ADD COLUMN IF NOT EXISTS show_on_profile boolean NOT NULL DEFAULT false;

ALTER TABLE listing.listings
  ADD COLUMN IF NOT EXISTS agent_user_id uuid REFERENCES identity.users(id);
CREATE INDEX IF NOT EXISTS ix_listings_agent ON listing.listings (account_id, agent_user_id)
  WHERE agent_user_id IS NOT NULL;

INSERT INTO admin.settings (key, value, description) VALUES
 ('feeds.max_per_account', '3', 'Listing feeds one agency can connect (1 to 20).'),
 ('feeds.max_items', '2000', 'Most listings read from one feed file; the rest are skipped (10 to 10000).'),
 ('feeds.max_bytes', '20971520', 'Largest feed file read, in bytes (1 MB to 50 MB).')
ON CONFLICT (key) DO NOTHING;

DROP TRIGGER IF EXISTS trg_touch_updated_at ON listing.feeds;
SELECT core.add_touch_trigger('listing.feeds');
DROP TRIGGER IF EXISTS trg_touch_updated_at ON listing.leads;
SELECT core.add_touch_trigger('listing.leads');
