-- How a listing's agent steps down: a first drop, then smaller ones down to the smallest drop.
--
-- Seen from the seller: "list at 100, lowest 60, drop 10 at first and 5 later" opens at 90, then 85, and so on,
-- never all at once. min_step_amount (already here) is the smallest drop; first_step_amount is the first one.
-- 0 means the agent picks: a tenth of the gap between the asking and the lowest price, never under the smallest drop.
ALTER TABLE negotiation.listing_agents
  ADD COLUMN first_step_amount bigint NOT NULL DEFAULT 0 CHECK (first_step_amount >= 0);
