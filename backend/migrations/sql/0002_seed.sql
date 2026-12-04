-- =============================================================================
-- SEED (minimum for Phase 1). Run as a separate migration.
-- =============================================================================

INSERT INTO i18n.languages (code, name_native, name_en, direction, is_default, sort_order) VALUES
  ('en','English','English','ltr', true, 1),
  ('sq','Shqip','Albanian','ltr', false, 2),
  ('it','Italiano','Italian','ltr', false, 3),
  ('ar','العربية','Arabic','rtl', false, 4),
  ('de','Deutsch','German','ltr', false, 5),
  ('tr','Türkçe','Turkish','ltr', false, 6);

INSERT INTO geo.currencies (code, name, minor_units, symbol) VALUES
  ('EUR','Euro',2,'€'),
  ('ALL','Albanian lek',2,'L'),
  ('USD','US dollar',2,'$'),
  ('GBP','Pound sterling',2,'£');

INSERT INTO geo.countries (code, name_i18n, default_currency, default_locale, supported_locales,
                           phone_prefix, area_unit, timezone, is_active, launched_at) VALUES
  ('AL', '{"en":"Albania","sq":"Shqipëria","it":"Albania","ar":"ألبانيا"}', 'EUR', 'sq',
   '{sq,en,it,ar}', '+355', 'm2', 'Europe/Tirane', true, now());

INSERT INTO catalog.transaction_types (key, name_i18n, price_period, sort_order) VALUES
  ('sale',       '{"en":"For sale","sq":"Në shitje"}',            'once',  1),
  ('rent_long',  '{"en":"Long-term rent","sq":"Me qira afatgjatë"}','month', 2),
  ('rent_short', '{"en":"Short-term rent","sq":"Me qira ditore"}', 'night', 3);

INSERT INTO catalog.sectors (key, name_i18n, is_active, launched_countries, capabilities, sort_order) VALUES
  ('real_estate', '{"en":"Real Estate","sq":"Pasuri të paluajtshme","ar":"عقارات"}', true, '{AL}',
   '{map,negotiation,appointments,reservation,booking}', 1),
  ('vehicles',    '{"en":"Vehicles","sq":"Automjete","ar":"مركبات"}', true, '{AL}',
   '{negotiation,appointments}', 2);
