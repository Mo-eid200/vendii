-- =============================================================================
-- VENDII — 0016 Guided posting: sector → type → deal, richer real-estate details, scooters, ad placements
--  * Real estate: studios and condos as their own types; finishing, construction status and handover
--    date; payment options for sales (cash, installments, bank mortgage) with down payment and period;
--    villas and houses get garden and plot area; land gets frontage, depth, road access, permit, connections.
--  * Vehicles: scooters as their own type; body types for vans, minibuses, buses, trucks and motorhomes.
--  * A one-line summary on every listing, shown on its card.
--  * More ad placements: between the homepage rows, at the top of search, under the listing details.
-- =============================================================================

ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS summary text NOT NULL DEFAULT ''
  CHECK (char_length(summary) <= 160);

INSERT INTO catalog.attribute_definitions (key, data_type, unit_kind, canonical_unit, label_i18n, validation, options_source, is_pii) VALUES
 ('finishing', 'enum', NULL, NULL, '{"en": "Finishing", "sq": "Përfundimi", "ar": "التشطيب", "it": "Finiture"}', '{}', 'attribute_options', false),
 ('construction_status', 'enum', NULL, NULL, '{"en": "Construction", "sq": "Ndërtimi", "ar": "حالة البناء", "it": "Costruzione"}', '{}', 'attribute_options', false),
 ('delivery_date', 'date', NULL, NULL, '{"en": "Handover date", "sq": "Data e dorëzimit", "ar": "موعد الاستلام", "it": "Data di consegna"}', '{}', NULL, false),
 ('payment_options', 'multi_enum', NULL, NULL, '{"en": "Payment", "sq": "Pagesa", "ar": "طريقة الدفع", "it": "Pagamento"}', '{}', 'attribute_options', false),
 ('down_payment_pct', 'integer', NULL, NULL, '{"en": "Down payment (%)", "sq": "Paradhënia (%)", "ar": "المقدم (%)", "it": "Anticipo (%)"}', '{"min": 0, "max": 100}', NULL, false),
 ('installment_years', 'integer', NULL, NULL, '{"en": "Installment period (years)", "sq": "Periudha e kësteve (vite)", "ar": "مدة التقسيط (سنوات)", "it": "Durata rate (anni)"}', '{"min": 1, "max": 30}', NULL, false),
 ('garden_area_m2', 'measure', 'area', 'm2', '{"en": "Garden area", "sq": "Sipërfaqja e kopshtit", "ar": "مساحة الحديقة", "it": "Superficie giardino"}', '{"min": 1, "max": 1000000}', NULL, false),
 ('land_frontage_m', 'integer', NULL, NULL, '{"en": "Frontage (m)", "sq": "Fasada (m)", "ar": "طول الواجهة (م)", "it": "Fronte (m)"}', '{"min": 1, "max": 10000}', NULL, false),
 ('land_depth_m', 'integer', NULL, NULL, '{"en": "Depth (m)", "sq": "Thellësia (m)", "ar": "العمق (م)", "it": "Profondità (m)"}', '{"min": 1, "max": 10000}', NULL, false),
 ('road_access', 'boolean', NULL, NULL, '{"en": "Road access", "sq": "Qasje në rrugë", "ar": "يطل على طريق", "it": "Accesso stradale"}', '{}', NULL, false),
 ('building_permit', 'boolean', NULL, NULL, '{"en": "Building permit", "sq": "Leje ndërtimi", "ar": "رخصة بناء", "it": "Permesso di costruire"}', '{}', NULL, false),
 ('land_utilities', 'multi_enum', NULL, NULL, '{"en": "Connections", "sq": "Lidhjet", "ar": "المرافق المتوفرة", "it": "Allacci"}', '{}', 'attribute_options', false),
 ('bathrooms_ensuite', 'integer', NULL, NULL, '{"en": "En-suite bathrooms", "sq": "Banjo në dhomë", "ar": "حمامات داخل الغرف", "it": "Bagni in camera"}', '{"min": 0, "max": 20}', NULL, false)
ON CONFLICT (key) DO NOTHING;

CREATE TEMP TABLE _o16 (attr text, val text, label jsonb, sort int) ON COMMIT DROP;
INSERT INTO _o16 VALUES
 ('finishing', 'fully_finished', '{"en": "Fully finished", "sq": "Plotësisht e përfunduar", "ar": "تشطيب كامل", "it": "Finito"}', 1),
 ('finishing', 'semi_finished', '{"en": "Semi-finished", "sq": "Gjysmë e përfunduar", "ar": "نصف تشطيب", "it": "Semifinito"}', 2),
 ('finishing', 'core_shell', '{"en": "Not finished (shell)", "sq": "Pa përfunduar (karabina)", "ar": "بدون تشطيب (على الطوب)", "it": "Al grezzo"}', 3),
 ('finishing', 'luxury', '{"en": "Luxury finish", "sq": "Përfundim luksoz", "ar": "تشطيب فاخر", "it": "Finiture di lusso"}', 4),
 ('construction_status', 'ready', '{"en": "Ready to move in", "sq": "Gati për banim", "ar": "جاهز للسكن", "it": "Pronto"}', 1),
 ('construction_status', 'under_construction', '{"en": "Under construction", "sq": "Në ndërtim", "ar": "تحت الإنشاء", "it": "In costruzione"}', 2),
 ('construction_status', 'off_plan', '{"en": "Off-plan", "sq": "Në projekt", "ar": "على الخريطة", "it": "Su progetto"}', 3),
 ('payment_options', 'cash', '{"en": "Cash", "sq": "Para në dorë", "ar": "كاش", "it": "Contanti"}', 1),
 ('payment_options', 'installments', '{"en": "Installments", "sq": "Me këste", "ar": "تقسيط", "it": "Rateale"}', 2),
 ('payment_options', 'bank_mortgage', '{"en": "Bank mortgage", "sq": "Kredi bankare", "ar": "تمويل بنكي", "it": "Mutuo bancario"}', 3),
 ('land_utilities', 'electricity', '{"en": "Electricity", "sq": "Energji elektrike", "ar": "كهرباء", "it": "Elettricità"}', 1),
 ('land_utilities', 'water', '{"en": "Water", "sq": "Ujë", "ar": "مياه", "it": "Acqua"}', 2),
 ('land_utilities', 'sewage', '{"en": "Sewage", "sq": "Kanalizim", "ar": "صرف صحي", "it": "Fognatura"}', 3),
 ('land_utilities', 'gas', '{"en": "Gas", "sq": "Gaz", "ar": "غاز", "it": "Gas"}', 4),
 ('land_utilities', 'internet', '{"en": "Internet", "sq": "Internet", "ar": "إنترنت", "it": "Internet"}', 5),
 ('body_type', 'minivan', '{"en": "Minivan / MPV", "sq": "Minivan", "ar": "ميني فان", "it": "Monovolume"}', 20),
 ('body_type', 'minibus', '{"en": "Minibus", "sq": "Minibus", "ar": "ميكروباص", "it": "Minibus"}', 21),
 ('body_type', 'bus', '{"en": "Bus", "sq": "Autobus", "ar": "أتوبيس", "it": "Autobus"}', 22),
 ('body_type', 'truck', '{"en": "Truck", "sq": "Kamion", "ar": "نقل / شاحنة", "it": "Camion"}', 23),
 ('body_type', 'motorhome', '{"en": "Motorhome", "sq": "Autokampier", "ar": "كرفان", "it": "Camper"}', 24);
INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n, sort_order)
SELECT a.id, o.val, o.label, o.sort FROM _o16 o JOIN catalog.attribute_definitions a ON a.key = o.attr
 WHERE NOT EXISTS (SELECT 1 FROM catalog.attribute_options x WHERE x.attribute_id = a.id AND x.value_key = o.val
                     AND x.parent_option_id IS NULL);

-- New types --------------------------------------------------------------------------------------
INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT 'real_estate', p.id, x.slug, ('real_estate.residential.' || x.slug)::ltree, 3, x.name::jsonb, x.icon, true, x.sort
  FROM (VALUES
    ('studios', '{"en":"Studios","sq":"Garsoniere","ar":"استوديو","it":"Monolocali"}', 'square', 2),
    ('condos',  '{"en":"Condos & penthouses","sq":"Kondominium & penthouse","ar":"كوندو وبنتهاوس","it":"Attici e condomini"}', 'building-2', 3)
  ) AS x(slug, name, icon, sort), catalog.categories p
 WHERE p.path = 'real_estate.residential'
ON CONFLICT (path) DO NOTHING;

INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT 'vehicles', p.id, 'scooters', 'vehicles.scooters'::ltree, 2,
       '{"en":"Scooters","sq":"Skuter","ar":"سكوتر","it":"Scooter"}'::jsonb, 'bike', true, 4
  FROM catalog.categories p WHERE p.path = 'vehicles'
ON CONFLICT (path) DO NOTHING;

-- Studios and condos deal like apartments; scooters like motorcycles (same makes, models and rentals).
INSERT INTO catalog.category_transaction_types (category_id, transaction_type, workflow_key)
SELECT n.id, t.transaction_type, t.workflow_key
  FROM catalog.category_transaction_types t
  JOIN catalog.categories src ON src.id = t.category_id
  JOIN catalog.categories n ON (src.path = 'real_estate.residential.apartments' AND n.path IN ('real_estate.residential.studios', 'real_estate.residential.condos'))
                            OR (src.path = 'vehicles.motorcycles' AND n.path = 'vehicles.scooters')
ON CONFLICT (category_id, transaction_type) DO NOTHING;

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types, validation_override)
SELECT n.id, ca.attribute_id, ca.is_required, ca.is_filterable, ca.filter_widget, ca.is_searchable, ca.show_in_card,
       ca.form_group, ca.sort_order, ca.applies_to_transaction_types, ca.validation_override
  FROM catalog.category_attributes ca
  JOIN catalog.categories src ON src.id = ca.category_id
  JOIN catalog.categories n ON (src.path = 'real_estate.residential.apartments' AND n.path IN ('real_estate.residential.studios', 'real_estate.residential.condos'))
                            OR (src.path = 'vehicles.motorcycles' AND n.path = 'vehicles.scooters')
ON CONFLICT (category_id, attribute_id) DO NOTHING;

CREATE TEMP TABLE _w16 (path text, attr text, req bool, filt bool, widget text, srch bool, card bool, grp text, sort int, txs text[]) ON COMMIT DROP;
INSERT INTO _w16 VALUES
 ('real_estate.residential', 'finishing', false, true, 'multi_select', true, true, 'details', 5, NULL::text[]),
 ('real_estate.residential', 'construction_status', false, true, 'multi_select', true, false, 'details', 6, '{sale}'::text[]),
 ('real_estate.residential', 'delivery_date', false, false, NULL, false, false, 'details', 7, '{sale}'::text[]),
 ('real_estate.commercial', 'finishing', false, true, 'multi_select', true, true, 'details', 5, NULL::text[]),
 ('real_estate.commercial', 'construction_status', false, true, 'multi_select', true, false, 'details', 6, '{sale}'::text[]),
 ('real_estate.commercial', 'delivery_date', false, false, NULL, false, false, 'details', 7, '{sale}'::text[]),
 ('real_estate', 'payment_options', false, true, 'multi_select', true, false, 'payment', 40, '{sale}'::text[]),
 ('real_estate', 'down_payment_pct', false, false, NULL, false, false, 'payment', 41, '{sale}'::text[]),
 ('real_estate', 'installment_years', false, false, NULL, false, false, 'payment', 42, '{sale}'::text[]),
 ('real_estate.residential.villas', 'garden_area_m2', false, true, 'range', false, true, 'basics', 8, NULL::text[]),
 ('real_estate.residential.villas', 'land_area_m2', false, true, 'range', false, false, 'basics', 9, NULL::text[]),
 ('real_estate.residential.houses', 'garden_area_m2', false, true, 'range', false, false, 'basics', 8, NULL::text[]),
 ('real_estate.residential.houses', 'land_area_m2', false, true, 'range', false, false, 'basics', 9, NULL::text[]),
 ('real_estate.residential.villas', 'bathrooms_ensuite', false, false, NULL, false, false, 'details', 10, NULL::text[]),
 ('real_estate.land', 'land_frontage_m', false, false, NULL, false, false, 'basics', 3, NULL::text[]),
 ('real_estate.land', 'land_depth_m', false, false, NULL, false, false, 'basics', 4, NULL::text[]),
 ('real_estate.land', 'road_access', false, true, 'toggle', false, true, 'features', 5, NULL::text[]),
 ('real_estate.land', 'building_permit', false, true, 'toggle', false, true, 'features', 6, NULL::text[]),
 ('real_estate.land', 'land_utilities', false, true, 'multi_select', false, false, 'features', 7, NULL::text[]);
INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types)
SELECT c.id, a.id, w.req, w.filt, w.widget, w.srch, w.card, w.grp, w.sort, w.txs
  FROM _w16 w JOIN catalog.categories c ON c.path = w.path::ltree JOIN catalog.attribute_definitions a ON a.key = w.attr
ON CONFLICT (category_id, attribute_id) DO NOTHING;

-- Land: the zoning answers "agricultural or building land" and comes first.
UPDATE catalog.category_attributes ca SET sort_order = 0, show_in_card = true
  FROM catalog.attribute_definitions a, catalog.categories c
 WHERE ca.attribute_id = a.id AND a.key = 'zoning' AND ca.category_id = c.id AND c.path = 'real_estate.land';

-- Ad placements --------------------------------------------------------------------------------
INSERT INTO ads.placements (key, page, format, sizes, max_items, frequency_cap_per_day, source, every_n) VALUES
  ('home.after_homes',    'home', 'banner_wide', '{"desktop":{"w":1200,"h":200},"mobile":{"w":360,"h":200}}', 1, 6, 'house', 8),
  ('home.after_vehicles', 'home', 'banner_wide', '{"desktop":{"w":1200,"h":200},"mobile":{"w":360,"h":200}}', 1, 6, 'house', 8),
  ('search.top',          'search', 'banner_wide', '{"desktop":{"w":1200,"h":160},"mobile":{"w":360,"h":160}}', 1, 8, 'house', 8),
  ('listing.below_details', 'listing_detail', 'banner_wide', '{"desktop":{"w":800,"h":200},"mobile":{"w":360,"h":200}}', 1, 8, 'house', 8)
ON CONFLICT (key) DO NOTHING;
