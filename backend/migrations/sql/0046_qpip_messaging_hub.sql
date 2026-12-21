-- 0046: Q-pip as VENDII's messaging hub.
--
--   * integrations.qpip_hub is the one Q-pip company that holds VENDII's own conversations: support (with teams,
--     agents and assignment) and the chats between buyers and sellers about a listing. Everyone with a VENDII
--     account signs in to it with a 5-minute SSO token; staff with messaging permissions sign in as agents.
--     The SSO and webhook secrets are sealed with VENDII_INTEGRATIONS_ENC_KEY, never stored in clear.
--   * integrations.qpip_deals remembers each listing chat VENDII opened there (one per buyer per listing), so a
--     listing that ends closes its chats, and a listing that comes back reopens them.
--   * messaging.provider says where a new listing chat opens: 'vendii' (VENDII's own messenger, the default)
--     or 'qpip' (the hub). Chats that already exist stay where they are.
--   * messaging.dock shows the floating messages button (like LinkedIn's) to signed-in people.

CREATE TABLE integrations.qpip_hub (
  id                 boolean PRIMARY KEY DEFAULT true CHECK (id),   -- one row
  tenant_id          text NOT NULL UNIQUE,                          -- the Q-pip company id
  sso_secret_enc     bytea NOT NULL,
  webhook_id         text,
  webhook_secret_enc bytea,
  last_synced_at     timestamptz,
  last_error         text,
  created_by         uuid REFERENCES identity.users(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('integrations.qpip_hub');

CREATE TABLE integrations.qpip_deals (
  deal_key           text PRIMARY KEY,                              -- 'listing:<listing id>:<buyer account id>'
  listing_id         uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  buyer_account_id   uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  answered_by        uuid REFERENCES identity.users(id) ON DELETE SET NULL,   -- who answers for the seller
  conversation_id    text NOT NULL,                                 -- the Q-pip conversation id
  closed_reason      text CHECK (closed_reason IN ('sold','rented','expired','cancelled','removed','ended')),
  closed_at          timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  UNIQUE (listing_id, buyer_account_id)
);
SELECT core.add_touch_trigger('integrations.qpip_deals');
CREATE INDEX ix_qpip_deals_open ON integrations.qpip_deals (listing_id) WHERE closed_at IS NULL;
CREATE INDEX ix_qpip_deals_closed ON integrations.qpip_deals (listing_id) WHERE closed_at IS NOT NULL;
CREATE INDEX ix_qpip_deals_answered ON integrations.qpip_deals (answered_by) WHERE answered_by IS NOT NULL;

INSERT INTO admin.settings (key, value, description) VALUES
  ('messaging.provider', '"vendii"', 'Where a new listing chat opens: vendii (VENDII''s own messenger) or qpip (the messaging hub)'),
  ('messaging.dock', 'false', 'Show the floating messages button to signed-in people (needs the messaging hub)')
ON CONFLICT (key) DO NOTHING;
