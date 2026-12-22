-- 0053: the seller's AI assistant in listing chats on the messages hub.
--
-- When a buyer writes in a listing chat, the seller's assistant (Assistant settings, paid from AI credits) can answer
-- in the seller's name, marked as an AI, from the listing's facts and the seller's own notes. Price talk goes to
-- "Make an offer", where the seller's negotiation agent (per listing, by plan) bargains inside the seller's sealed
-- lowest price, and each offer shows in the chat. Neither agent ever closes a deal: the seller confirms, and can take
-- any chat over at once; from then on the assistant stays out of it.
CREATE TABLE integrations.qpip_deal_agent (
  deal_key          text PRIMARY KEY REFERENCES integrations.qpip_deals(deal_key) ON DELETE CASCADE,
  replies           int NOT NULL DEFAULT 0,
  paused_at         timestamptz,                                         -- the seller took the chat over
  paused_by         uuid REFERENCES identity.users(id) ON DELETE SET NULL,
  last_buyer_message bigint,                                             -- Q-pip message id the assistant last saw
  updated_at        timestamptz NOT NULL DEFAULT now()
);

INSERT INTO admin.settings (key, value, description) VALUES
  ('negotiation.report_size', '5', 'How many best offers the seller''s agent report shows (3 to 10)')
ON CONFLICT (key) DO NOTHING;

-- The seller hears once when their agent has enough offers for the best-offers report.
ALTER TABLE negotiation.listing_agents ADD COLUMN IF NOT EXISTS report_notified_at timestamptz;

-- The seller's agent bargains in the chat itself, down the listing's price ladder (first drop, then smaller ones,
-- never below the sealed lowest price). Where it stands, the buyer's best offer, and the next price it will say once
-- its pause is over ("let me see what I can do"), so a restart never loses or repeats a reply.
ALTER TABLE integrations.qpip_deal_agent
  ADD COLUMN rung              int NOT NULL DEFAULT 0,        -- 0 = the asking price
  ADD COLUMN our_price         bigint,                        -- the last price the agent offered
  ADD COLUMN best_offer        bigint,                        -- the buyer's best offer so far
  ADD COLUMN due_at            timestamptz,                   -- a price reply waits for its pause
  ADD COLUMN due_rung          int,
  ADD COLUMN due_price         bigint,
  ADD COLUMN due_lang          text,
  ADD COLUMN due_text          text,                          -- the buyer's message it answers (for the wording)
  ADD COLUMN waiting_owner_at  timestamptz;                   -- the buyer reached a price the owner must confirm
CREATE INDEX qpip_deal_agent_due ON integrations.qpip_deal_agent (due_at) WHERE due_at IS NOT NULL;
CREATE INDEX qpip_deal_agent_best ON integrations.qpip_deal_agent (best_offer DESC NULLS LAST);
