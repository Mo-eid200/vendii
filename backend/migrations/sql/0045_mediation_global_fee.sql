-- Mediation fees: one rule for every country.
--
-- A fee rule with no country applies in every country that has no rule of its own for that kind of deal (sale or
-- rent), so one worldwide rate can be set once and changed later, and a country can still get its own rate. A
-- percentage rule works on any currency; its price bands and its minimum and maximum fee are in its own currency and
-- only apply to listings priced in that currency.

ALTER TABLE listing.mediation_fees ALTER COLUMN country_code DROP NOT NULL;

-- The per-country rule never sees two worldwide rules (NULL never equals NULL), so worldwide bands get their own guard.
ALTER TABLE listing.mediation_fees
  ADD CONSTRAINT ex_mf_band_global EXCLUDE USING gist (
    transaction WITH =, currency WITH =, int8range(min_price, max_price) WITH &&
  ) WHERE (is_active AND country_code IS NULL);
