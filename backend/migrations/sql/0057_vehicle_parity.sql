-- =============================================================================
-- VENDII — 0057 Vehicles get what homes have
--  * Payment options on vehicle sales: cash, installments, bank financing, with down payment and period
--    (the same attributes homes use, so search, cards and the "installments" deal work the same way).
--  * "Bank mortgage" reads "Bank financing": the option now serves cars as well as homes (same key).
--  * The "Verified" badge of a vehicle falls away when what staff checked changes: its VIN, make, model or year
--    (as a property's does when its place, kind or size changes).
-- Schemas are recompiled by `vendii migrate` (it runs `catalog publish` after upgrading).
-- =============================================================================

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types)
SELECT c.id, a.id, w.req, w.filt, w.widget, w.srch, w.card, w.grp, w.sort, w.txs
  FROM (VALUES
    ('vehicles', 'payment_options', false, true, 'multi_select', true, false, 'payment', 40, '{sale}'::text[]),
    ('vehicles', 'down_payment_pct', false, false, NULL, false, false, 'payment', 41, '{sale}'::text[]),
    ('vehicles', 'installment_years', false, false, NULL, false, false, 'payment', 42, '{sale}'::text[])
  ) AS w(path, attr, req, filt, widget, srch, card, grp, sort, txs)
  JOIN catalog.categories c ON c.path = w.path::ltree
  JOIN catalog.attribute_definitions a ON a.key = w.attr
ON CONFLICT (category_id, attribute_id) DO NOTHING;

UPDATE catalog.attribute_options o
   SET label_i18n = o.label_i18n || '{"en": "Bank financing", "it": "Finanziamento bancario"}'::jsonb
  FROM catalog.attribute_definitions a
 WHERE o.attribute_id = a.id AND a.key = 'payment_options' AND o.value_key = 'bank_mortgage';

CREATE OR REPLACE FUNCTION listing.expire_verification_on_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.location_id IS DISTINCT FROM OLD.location_id
     OR NEW.point IS DISTINCT FROM OLD.point
     OR NEW.address IS DISTINCT FROM OLD.address
     OR NEW.category_id IS DISTINCT FROM OLD.category_id
     OR NEW.account_id IS DISTINCT FROM OLD.account_id
     OR (NEW.attributes -> 'area_m2') IS DISTINCT FROM (OLD.attributes -> 'area_m2')
     OR (NEW.attributes -> 'land_area_m2') IS DISTINCT FROM (OLD.attributes -> 'land_area_m2')
     OR (NEW.attributes -> 'vin') IS DISTINCT FROM (OLD.attributes -> 'vin')
     OR (NEW.attributes -> 'make') IS DISTINCT FROM (OLD.attributes -> 'make')
     OR (NEW.attributes -> 'model') IS DISTINCT FROM (OLD.attributes -> 'model')
     OR (NEW.attributes -> 'year') IS DISTINCT FROM (OLD.attributes -> 'year') THEN
    UPDATE listing.verifications SET status = 'expired', expired_reason = 'listing_changed'
     WHERE listing_id = NEW.id AND status IN ('verified','pending');
  END IF;
  RETURN NEW;
END $$;
