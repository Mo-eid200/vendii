-- 0010: messenger upgrade — presence and status, privacy (last seen, read receipts), delivered/seen,
--       sounds and desktop alerts, a personal reply agent per account, and agent-to-agent conversations.

-- -----------------------------------------------------------------------------------------------------------
-- Presence and messenger preferences (one row per account, created on first use)
--   mode: auto (online when connected) | away | busy | invisible (always shown offline, last seen hidden)
--   "online now" itself lives in Redis (live connections); last_seen_at is written when the last one closes.
-- -----------------------------------------------------------------------------------------------------------
CREATE TABLE messaging.presence (
  account_id      uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  mode            text NOT NULL DEFAULT 'auto' CHECK (mode IN ('auto','away','busy','invisible')),
  status_text     text CHECK (char_length(status_text) <= 80),
  status_emoji    text CHECK (char_length(status_emoji) <= 8),
  status_until    timestamptz,                       -- custom status clears itself after this
  last_seen_at    timestamptz,
  show_last_seen  boolean NOT NULL DEFAULT true,     -- off: others don't see yours, you don't see theirs
  read_receipts   boolean NOT NULL DEFAULT true,     -- off: no "seen" either way (delivered still shown)
  sound           boolean NOT NULL DEFAULT true,
  desktop_alerts  boolean NOT NULL DEFAULT false,
  updated_at      timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('messaging.presence');

ALTER TABLE messaging.participants
  ADD COLUMN last_delivered_message_id uuid,
  ADD COLUMN archived boolean NOT NULL DEFAULT false,
  ADD COLUMN agent_paused boolean NOT NULL DEFAULT false;     -- "don't let my assistant answer here"

-- -----------------------------------------------------------------------------------------------------------
-- Personal reply agent: answers in the account's name, from what the account wrote here, and hands over
-- to the person for anything it cannot answer, prices, commitments or sensitive topics.
-- -----------------------------------------------------------------------------------------------------------
CREATE TABLE messaging.reply_agents (
  account_id       uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  enabled          boolean NOT NULL DEFAULT false,
  mode             text NOT NULL DEFAULT 'when_away' CHECK (mode IN ('when_away','always')),
  name             text NOT NULL DEFAULT 'Assistant' CHECK (char_length(name) BETWEEN 1 AND 40),
  tone             text NOT NULL DEFAULT 'friendly' CHECK (tone IN ('friendly','formal','brief')),
  greeting         text CHECK (char_length(greeting) <= 500),
  about            text CHECK (char_length(about) <= 3000),      -- who you are, what you sell, areas you cover
  hours            text CHECK (char_length(hours) <= 300),       -- when you answer yourself / viewings
  policies         text CHECK (char_length(policies) <= 3000),   -- viewings, deposits, documents, delivery
  faqs             jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(faqs) = 'array'),   -- [{q, a}]
  handoff_topics   text[] NOT NULL DEFAULT '{}',                 -- words that always go to the person
  share_listing_facts boolean NOT NULL DEFAULT true,
  talk_to_agents   boolean NOT NULL DEFAULT true,                -- may hold conversations with other agents
  reply_delay_s    int NOT NULL DEFAULT 20 CHECK (reply_delay_s BETWEEN 0 AND 600),
  max_replies_per_conversation int NOT NULL DEFAULT 12 CHECK (max_replies_per_conversation BETWEEN 1 AND 100),
  replies_sent     int NOT NULL DEFAULT 0,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('messaging.reply_agents');

-- Agent-to-agent sessions: "ask their agent about X". Bounded by turns; ends with a summary for the person.
CREATE TABLE messaging.agent_sessions (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  conversation_id  uuid NOT NULL REFERENCES messaging.conversations(id) ON DELETE CASCADE,
  started_by_account_id uuid NOT NULL REFERENCES identity.accounts(id),
  goal             text NOT NULL CHECK (char_length(goal) BETWEEN 3 AND 1000),
  questions        jsonb NOT NULL DEFAULT '[]'::jsonb,           -- [{q, answer, answered_by}]
  status           text NOT NULL DEFAULT 'running' CHECK (status IN ('running','done','handed_over','stopped')),
  turns            int NOT NULL DEFAULT 0,
  max_turns        int NOT NULL DEFAULT 8 CHECK (max_turns BETWEEN 2 AND 30),
  summary          text,
  created_at       timestamptz NOT NULL DEFAULT now(),
  finished_at      timestamptz
);
CREATE INDEX ix_agent_sessions_conv ON messaging.agent_sessions (conversation_id, created_at DESC);

-- Message search across a person's conversations uses the existing ix_messages_fts index.

INSERT INTO admin.settings (key, value, description) VALUES
  ('messaging.agent_max_consecutive', '6', 'Most messages agents may exchange in a row before the people are asked to step in'),
  ('messaging.agent_reply_default_delay_s', '20', 'Seconds a reply agent waits before answering (the person may answer first)'),
  ('messaging.presence_away_after_s', '300', 'Seconds without activity before someone shows as away')
ON CONFLICT (key) DO NOTHING;
