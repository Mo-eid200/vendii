-- Team inbox: mail to support@, info@, admin@, marketing@vendii.net arrives through Resend's receiving
-- webhook, is filed by mailbox and threaded, and is answered from the dashboard from the same address.

CREATE TABLE admin.mailboxes (
  address      text PRIMARY KEY CHECK (address ~ '^[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}$'),
  name         text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),       -- "VENDII Support"
  description  text,
  signature    text CHECK (signature IS NULL OR length(signature) <= 2000),
  notify_emails text[] NOT NULL DEFAULT '{}',                               -- personal inboxes told about new mail
  is_catch_all boolean NOT NULL DEFAULT false,                              -- mail for unknown addresses lands here
  is_active    boolean NOT NULL DEFAULT true,
  sort         smallint NOT NULL DEFAULT 0,
  created_at   timestamptz NOT NULL DEFAULT now(),
  updated_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX ux_mailboxes_catch_all ON admin.mailboxes (is_catch_all) WHERE is_catch_all;
SELECT core.add_touch_trigger('admin.mailboxes');

CREATE TABLE admin.inbox_threads (
  id                uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  mailbox           text NOT NULL REFERENCES admin.mailboxes(address) ON UPDATE CASCADE,
  subject           text NOT NULL DEFAULT '(no subject)' CHECK (length(subject) <= 500),
  counterpart_email text NOT NULL,
  counterpart_name  text,
  status            text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'pending', 'closed', 'spam')),
  unread            boolean NOT NULL DEFAULT true,
  assignee_user_id  uuid REFERENCES identity.users(id),
  message_count     integer NOT NULL DEFAULT 0,
  snippet           text,
  last_message_at   timestamptz NOT NULL DEFAULT now(),
  created_at        timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_inbox_threads_box ON admin.inbox_threads (mailbox, status, last_message_at DESC);
CREATE INDEX ix_inbox_threads_who ON admin.inbox_threads (counterpart_email);

CREATE TABLE admin.inbox_messages (
  id             uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  thread_id      uuid NOT NULL REFERENCES admin.inbox_threads(id) ON DELETE CASCADE,
  direction      text NOT NULL CHECK (direction IN ('in', 'out')),
  resend_id      text UNIQUE,
  message_id     text,                     -- the RFC 5322 Message-ID, for threading replies
  refs           text[] NOT NULL DEFAULT '{}',
  from_email     text NOT NULL,
  from_name      text,
  to_emails      text[] NOT NULL DEFAULT '{}',
  cc_emails      text[] NOT NULL DEFAULT '{}',
  subject        text,
  body_text      text,
  body_html      text,
  attachments    jsonb NOT NULL DEFAULT '[]'::jsonb,
  author_user_id uuid REFERENCES identity.users(id),
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_inbox_messages_thread ON admin.inbox_messages (thread_id, created_at);
CREATE INDEX ix_inbox_messages_mid ON admin.inbox_messages (message_id) WHERE message_id IS NOT NULL;

INSERT INTO admin.mailboxes (address, name, description, is_catch_all, sort) VALUES
  ('support@vendii.net',   'VENDII Support',   'Help for buyers and sellers', false, 10),
  ('info@vendii.net',      'VENDII',           'General questions; also receives mail for unknown addresses', true, 20),
  ('marketing@vendii.net', 'VENDII Marketing', 'Advertising, banners and social media campaigns', false, 30),
  ('admin@vendii.net',     'VENDII Admin',     'Accounts, partners and legal', false, 40)
ON CONFLICT (address) DO NOTHING;

-- Who may read and answer the inbox.
UPDATE admin.staff_roles SET permissions = array(SELECT DISTINCT unnest(permissions || '{inbox.read,inbox.write}'::text[]))
 WHERE key IN ('admin', 'support');
UPDATE admin.staff_roles SET permissions = array(SELECT DISTINCT unnest(permissions || '{inbox.read}'::text[]))
 WHERE key = 'marketing';
