-- 0054: announcements by email (news, product updates, offers), like OpenQCore's broadcasts.
--
-- Staff write one announcement in the dashboard, with a version per language, pick who it goes to and send it.
-- Only people who turned "VENDII news and offers" on in their email settings get it (consent first), never an
-- address on the suppression list, and every message carries a one-click unsubscribe. The worker sends in small
-- batches; each person is a row, so a restart carries on where it stopped and nobody gets it twice.
CREATE TABLE notify.broadcasts (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  name          text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
  content       jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"en": {"subject", "preheader", "title", "body", "cta_label"}, ...}
  cta_url       text CHECK (cta_url IS NULL OR cta_url ~ '^(https://|/)'),
  audience      jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"account": "all|individual|business", "country": "AL", "locales": []}
  status        text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'sending', 'sent', 'cancelled')),
  total         int NOT NULL DEFAULT 0,
  sent          int NOT NULL DEFAULT 0,
  failed        int NOT NULL DEFAULT 0,
  skipped       int NOT NULL DEFAULT 0,
  created_by    uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  sent_by       uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  started_at    timestamptz,
  finished_at   timestamptz
);
CREATE INDEX ix_broadcasts_status ON notify.broadcasts (status, created_at DESC);
SELECT core.add_touch_trigger('notify.broadcasts');

CREATE TABLE notify.broadcast_recipients (
  broadcast_id  uuid NOT NULL REFERENCES notify.broadcasts(id) ON DELETE CASCADE,
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'sent', 'failed', 'skipped')),
  sent_at       timestamptz,
  PRIMARY KEY (broadcast_id, user_id)
);
CREATE INDEX ix_broadcast_recipients_queued ON notify.broadcast_recipients (broadcast_id) WHERE status = 'queued';

INSERT INTO admin.settings (key, value, description) VALUES
 ('notify.news_batch', '50', 'How many announcement emails the worker sends each minute (Resend''s plan sets the ceiling).')
ON CONFLICT (key) DO NOTHING;

-- The addresses the emails now come from get their own mailbox in the team inbox, so a reply lands in the right
-- place (Dashboard → Inbox). Mail to any other address still goes to the catch-all (info@).
INSERT INTO admin.mailboxes (address, name, description, is_catch_all, sort) VALUES
  ('security@vendii.net', 'VENDII Security', 'Replies to security alerts', false, 50),
  ('billing@vendii.net',  'VENDII Billing',  'Invoices, receipts and payments', false, 60),
  ('team@vendii.net',     'VENDII Teams',    'Replies to team invitations and team news', false, 70),
  ('news@vendii.net',     'VENDII News',     'Replies to announcements', false, 80)
ON CONFLICT (address) DO NOTHING;
