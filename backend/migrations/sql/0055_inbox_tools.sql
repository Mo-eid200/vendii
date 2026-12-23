-- 0055: the team inbox grows the tools a support desk needs: internal notes on a conversation, saved replies,
-- and a fast "assigned to me" view. Notes never leave VENDII; saved replies can be shared by every mailbox or
-- belong to one.

CREATE TABLE IF NOT EXISTS admin.inbox_notes (
  id             uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  thread_id      uuid NOT NULL REFERENCES admin.inbox_threads(id) ON DELETE CASCADE,
  author_user_id uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  body           text NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 5000),
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_inbox_notes_thread ON admin.inbox_notes (thread_id, created_at);

CREATE TABLE IF NOT EXISTS admin.inbox_saved_replies (
  id         uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  title      text NOT NULL CHECK (length(btrim(title)) BETWEEN 1 AND 120),
  body       text NOT NULL CHECK (length(btrim(body)) BETWEEN 1 AND 20000),
  mailbox    text REFERENCES admin.mailboxes(address) ON UPDATE CASCADE ON DELETE SET NULL,  -- NULL = every mailbox
  created_by uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('admin.inbox_saved_replies');

CREATE INDEX IF NOT EXISTS ix_inbox_threads_assignee ON admin.inbox_threads (assignee_user_id, last_message_at DESC)
  WHERE assignee_user_id IS NOT NULL;
