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

-- The starting worldwide rates (owner's choice, 19 Dec 2026; change them in Deals → Mediation fees):
--   sale: 1.5% of the price, at least €300 and at most €5,000
--   rent: 50% of one month's rent, at least €100
-- Added only where no worldwide rule exists yet for that kind of deal; the buyer or tenant pays, as with the
-- other rules' default.
INSERT INTO listing.mediation_fees (country_code, transaction, currency, fee_kind, fee_percent, min_fee, max_fee, paid_by)
SELECT NULL, v.transaction, 'EUR', 'percent', v.pct, v.lo, v.hi, 'buyer'
  FROM (VALUES ('sale', 1.5, 30000::bigint, 500000::bigint), ('rent', 50.0, 10000::bigint, NULL::bigint)) AS v(transaction, pct, lo, hi)
 WHERE NOT EXISTS (SELECT 1 FROM listing.mediation_fees f WHERE f.country_code IS NULL AND f.transaction = v.transaction
                     AND f.is_active);
