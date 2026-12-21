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
