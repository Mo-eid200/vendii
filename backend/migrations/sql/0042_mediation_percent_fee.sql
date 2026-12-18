-- Mediation fees as a percentage of the price, beside the fixed amounts.
--
-- A fee rule is now either 'fixed' (fee_amount, as before) or 'percent' (fee_percent of the price, with an optional
-- floor and cap in the rule's currency). Bands, countries, sale/rent and who pays work as before. A case keeps a copy
-- of the percentage it was opened with, so the fee can be worked out again on the price the two sides agree.

ALTER TABLE listing.mediation_fees
  ADD COLUMN IF NOT EXISTS fee_kind text NOT NULL DEFAULT 'fixed' CHECK (fee_kind IN ('fixed','percent')),
  ADD COLUMN IF NOT EXISTS fee_percent numeric(5,2) CHECK (fee_percent > 0 AND fee_percent <= 100),
  ADD COLUMN IF NOT EXISTS min_fee bigint CHECK (min_fee >= 0),   -- minor units; NULL = no floor
  ADD COLUMN IF NOT EXISTS max_fee bigint CHECK (max_fee > 0);    -- minor units; NULL = no cap

ALTER TABLE listing.mediation_fees ALTER COLUMN fee_amount DROP NOT NULL;

ALTER TABLE listing.mediation_fees
  ADD CONSTRAINT ck_mf_kind CHECK (
    (fee_kind = 'fixed' AND fee_amount IS NOT NULL AND fee_percent IS NULL AND min_fee IS NULL AND max_fee IS NULL)
    OR (fee_kind = 'percent' AND fee_amount IS NULL AND fee_percent IS NOT NULL)),
  ADD CONSTRAINT ck_mf_minmax CHECK (min_fee IS NULL OR max_fee IS NULL OR max_fee >= min_fee);

ALTER TABLE listing.mediation_cases
  ADD COLUMN IF NOT EXISTS fee_percent numeric(5,2) CHECK (fee_percent > 0 AND fee_percent <= 100),
  ADD COLUMN IF NOT EXISTS fee_min bigint CHECK (fee_min >= 0),
  ADD COLUMN IF NOT EXISTS fee_max bigint CHECK (fee_max > 0);
