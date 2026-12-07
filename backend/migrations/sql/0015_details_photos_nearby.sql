-- =============================================================================
-- VENDII — 0015 Complete listing details, photo allowance per plan, nearby places
--  * Real estate: parking (type and spaces), air conditioning, terrace, garden, pool, storage,
--    kitchen, orientation, building features (doorman, security, CCTV, fibre, generator, access...),
--    and rental terms (pets, bills included, deposit, minimum lease, available from).
--  * Vehicles: condition, drive, seats, owners, service history, accident-free, plates, registration,
--    warranty, emission class, equipment list; rental terms (driver age, km/day, insurance, driver, deposit).
--  * Plans carry `photos_per_listing`: 4 on the free plans, more with a subscription.
--  * Nearby places for a listing (transport stops, schools, hospitals, shops) cached per listing.
-- =============================================================================

INSERT INTO catalog.attribute_definitions (key, data_type, unit_kind, canonical_unit, label_i18n, validation, options_source, is_pii) VALUES
 ('parking_type', 'enum', NULL, NULL, '{"en": "Parking", "sq": "Parkimi", "ar": "موقف السيارات", "it": "Parcheggio"}', '{}', 'attribute_options', false),
 ('parking_spaces', 'integer', NULL, NULL, '{"en": "Parking spaces", "sq": "Vende parkimi", "ar": "عدد المواقف", "it": "Posti auto"}', '{"min": 0, "max": 20}', NULL, false),
 ('has_terrace', 'boolean', NULL, NULL, '{"en": "Terrace", "sq": "Tarracë", "ar": "تراس", "it": "Terrazzo"}', '{}', NULL, false),
 ('has_garden', 'boolean', NULL, NULL, '{"en": "Garden", "sq": "Kopsht", "ar": "حديقة", "it": "Giardino"}', '{}', NULL, false),
 ('has_pool', 'boolean', NULL, NULL, '{"en": "Swimming pool", "sq": "Pishinë", "ar": "مسبح", "it": "Piscina"}', '{}', NULL, false),
 ('has_storage', 'boolean', NULL, NULL, '{"en": "Storage room / cellar", "sq": "Depo / bodrum", "ar": "مخزن / قبو", "it": "Cantina / ripostiglio"}', '{}', NULL, false),
 ('air_conditioning', 'boolean', NULL, NULL, '{"en": "Air conditioning", "sq": "Kondicioner", "ar": "تكييف", "it": "Aria condizionata"}', '{}', NULL, false),
 ('kitchen_type', 'enum', NULL, NULL, '{"en": "Kitchen", "sq": "Kuzhina", "ar": "المطبخ", "it": "Cucina"}', '{}', 'attribute_options', false),
 ('orientation', 'multi_enum', NULL, NULL, '{"en": "Facing", "sq": "Orientimi", "ar": "الاتجاه", "it": "Esposizione"}', '{}', 'attribute_options', false),
 ('building_features', 'multi_enum', NULL, NULL, '{"en": "Building", "sq": "Ndërtesa", "ar": "المبنى", "it": "Edificio"}', '{}', 'attribute_options', false),
 ('pets_allowed', 'boolean', NULL, NULL, '{"en": "Pets allowed", "sq": "Lejohen kafshët", "ar": "يُسمح بالحيوانات الأليفة", "it": "Animali ammessi"}', '{}', NULL, false),
 ('utilities_included', 'boolean', NULL, NULL, '{"en": "Bills included", "sq": "Faturat të përfshira", "ar": "الفواتير مشمولة", "it": "Utenze incluse"}', '{}', NULL, false),
 ('deposit_months', 'integer', NULL, NULL, '{"en": "Deposit (months of rent)", "sq": "Depozita (muaj qiraje)", "ar": "التأمين (بعدد أشهر الإيجار)", "it": "Deposito (mensilità)"}', '{"min": 0, "max": 12}', NULL, false),
 ('min_lease_months', 'integer', NULL, NULL, '{"en": "Minimum lease (months)", "sq": "Qiraja minimale (muaj)", "ar": "أقل مدة إيجار (أشهر)", "it": "Durata minima (mesi)"}', '{"min": 1, "max": 60}', NULL, false),
 ('available_from', 'date', NULL, NULL, '{"en": "Available from", "sq": "E lirë nga", "ar": "متاح من", "it": "Disponibile dal"}', '{}', NULL, false),
 ('rooms_total', 'integer', NULL, NULL, '{"en": "Rooms in total", "sq": "Dhoma gjithsej", "ar": "إجمالي الغرف", "it": "Locali totali"}', '{"min": 1, "max": 50}', NULL, false),
 ('vehicle_condition', 'enum', NULL, NULL, '{"en": "Condition", "sq": "Gjendja", "ar": "الحالة", "it": "Condizione"}', '{}', 'attribute_options', false),
 ('drive', 'enum', NULL, NULL, '{"en": "Drive", "sq": "Tërheqja", "ar": "نظام الدفع", "it": "Trazione"}', '{}', 'attribute_options', false),
 ('seats', 'integer', NULL, NULL, '{"en": "Seats", "sq": "Ulëse", "ar": "المقاعد", "it": "Posti"}', '{"min": 1, "max": 60}', NULL, false),
 ('previous_owners', 'integer', NULL, NULL, '{"en": "Previous owners", "sq": "Pronarë të mëparshëm", "ar": "عدد الملاك السابقين", "it": "Proprietari precedenti"}', '{"min": 0, "max": 20}', NULL, false),
 ('service_history', 'boolean', NULL, NULL, '{"en": "Full service history", "sq": "Histori e plotë servisi", "ar": "سجل صيانة كامل", "it": "Tagliandi certificati"}', '{}', NULL, false),
 ('accident_free', 'boolean', NULL, NULL, '{"en": "Accident-free", "sq": "Pa aksidente", "ar": "بدون حوادث", "it": "Mai incidentato"}', '{}', NULL, false),
 ('plates', 'enum', NULL, NULL, '{"en": "Registration", "sq": "Targat", "ar": "اللوحات", "it": "Immatricolazione"}', '{}', 'attribute_options', false),
 ('registered_until', 'date', NULL, NULL, '{"en": "Registration valid until", "sq": "Regjistrimi deri më", "ar": "التسجيل ساري حتى", "it": "Revisione valida fino al"}', '{}', NULL, false),
 ('warranty', 'boolean', NULL, NULL, '{"en": "Under warranty", "sq": "Me garanci", "ar": "تحت الضمان", "it": "In garanzia"}', '{}', NULL, false),
 ('emission_class', 'enum', NULL, NULL, '{"en": "Emission class", "sq": "Klasa e emetimit", "ar": "فئة الانبعاثات", "it": "Classe ambientale"}', '{}', 'attribute_options', false),
 ('car_features', 'multi_enum', NULL, NULL, '{"en": "Equipment", "sq": "Pajisjet", "ar": "التجهيزات", "it": "Equipaggiamento"}', '{}', 'attribute_options', false),
 ('min_driver_age', 'integer', NULL, NULL, '{"en": "Minimum driver age", "sq": "Mosha minimale e shoferit", "ar": "أقل عمر للسائق", "it": "Età minima del conducente"}', '{"min": 18, "max": 30}', NULL, false),
 ('km_limit_per_day', 'integer', NULL, NULL, '{"en": "Kilometres included per day", "sq": "Km të përfshirë në ditë", "ar": "الكيلومترات المسموحة يوميًا", "it": "Km inclusi al giorno"}', '{"min": 0, "max": 2000}', NULL, false),
 ('insurance_included', 'boolean', NULL, NULL, '{"en": "Insurance included", "sq": "Sigurimi i përfshirë", "ar": "التأمين مشمول", "it": "Assicurazione inclusa"}', '{}', NULL, false),
 ('with_driver', 'boolean', NULL, NULL, '{"en": "Available with driver", "sq": "Me shofer", "ar": "متاحة مع سائق", "it": "Con autista"}', '{}', NULL, false),
 ('rental_deposit', 'integer', NULL, NULL, '{"en": "Security deposit (€)", "sq": "Depozita (€)", "ar": "مبلغ التأمين (€)", "it": "Cauzione (€)"}', '{"min": 0, "max": 100000}', NULL, false)
ON CONFLICT (key) DO NOTHING;

CREATE TEMP TABLE _o15 (attr text, val text, label jsonb, sort int) ON COMMIT DROP;
INSERT INTO _o15 VALUES
 ('parking_type', 'none', '{"en": "No parking", "sq": "Pa parkim", "ar": "بدون موقف", "it": "Nessun parcheggio"}', 1),
 ('parking_type', 'street', '{"en": "Street parking", "sq": "Parkim në rrugë", "ar": "موقف في الشارع", "it": "In strada"}', 2),
 ('parking_type', 'private_spot', '{"en": "Private parking spot", "sq": "Vend parkimi privat", "ar": "موقف خاص", "it": "Posto auto privato"}', 3),
 ('parking_type', 'garage', '{"en": "Garage", "sq": "Garazh", "ar": "مرآب", "it": "Garage"}', 4),
 ('parking_type', 'underground', '{"en": "Underground garage", "sq": "Garazh nëntokësor", "ar": "مرآب تحت الأرض", "it": "Garage sotterraneo"}', 5),
 ('kitchen_type', 'separate', '{"en": "Separate kitchen", "sq": "Kuzhinë e veçantë", "ar": "مطبخ منفصل", "it": "Cucina separata"}', 1),
 ('kitchen_type', 'open', '{"en": "Open-plan kitchen", "sq": "Kuzhinë e hapur", "ar": "مطبخ مفتوح", "it": "Cucina a vista"}', 2),
 ('kitchen_type', 'kitchenette', '{"en": "Kitchenette", "sq": "Kuzhinë e vogël", "ar": "مطبخ صغير", "it": "Angolo cottura"}', 3),
 ('orientation', 'north', '{"en": "North", "sq": "Veri", "ar": "شمال", "it": "Nord"}', 1),
 ('orientation', 'south', '{"en": "South", "sq": "Jug", "ar": "جنوب", "it": "Sud"}', 2),
 ('orientation', 'east', '{"en": "East", "sq": "Lindje", "ar": "شرق", "it": "Est"}', 3),
 ('orientation', 'west', '{"en": "West", "sq": "Perëndim", "ar": "غرب", "it": "Ovest"}', 4),
 ('building_features', 'doorman', '{"en": "Doorman / reception", "sq": "Portier", "ar": "بواب / استقبال", "it": "Portiere"}', 1),
 ('building_features', 'security_24h', '{"en": "24-hour security", "sq": "Siguri 24 orë", "ar": "حراسة 24 ساعة", "it": "Vigilanza 24h"}', 2),
 ('building_features', 'cctv', '{"en": "CCTV", "sq": "Kamera sigurie", "ar": "كاميرات مراقبة", "it": "Videosorveglianza"}', 3),
 ('building_features', 'intercom', '{"en": "Intercom", "sq": "Interfon", "ar": "انتركم", "it": "Citofono"}', 4),
 ('building_features', 'generator', '{"en": "Backup generator", "sq": "Gjenerator", "ar": "مولد احتياطي", "it": "Generatore"}', 5),
 ('building_features', 'water_tank', '{"en": "Water tank", "sq": "Depozitë uji", "ar": "خزان مياه", "it": "Serbatoio acqua"}', 6),
 ('building_features', 'fiber_internet', '{"en": "Fibre internet", "sq": "Internet me fibër", "ar": "إنترنت ألياف", "it": "Fibra ottica"}', 7),
 ('building_features', 'wheelchair_access', '{"en": "Wheelchair access", "sq": "Qasje për karrige me rrota", "ar": "مناسب للكراسي المتحركة", "it": "Accesso disabili"}', 8),
 ('building_features', 'gated_complex', '{"en": "Gated complex", "sq": "Kompleks i rrethuar", "ar": "مجمع مسوّر", "it": "Complesso recintato"}', 9),
 ('vehicle_condition', 'new', '{"en": "New", "sq": "E re", "ar": "جديدة", "it": "Nuovo"}', 1),
 ('vehicle_condition', 'used', '{"en": "Used", "sq": "E përdorur", "ar": "مستعملة", "it": "Usato"}', 2),
 ('vehicle_condition', 'damaged', '{"en": "Damaged", "sq": "E dëmtuar", "ar": "متضررة", "it": "Incidentato"}', 3),
 ('vehicle_condition', 'for_parts', '{"en": "For parts", "sq": "Për pjesë", "ar": "للقطع", "it": "Per ricambi"}', 4),
 ('drive', 'fwd', '{"en": "Front-wheel drive", "sq": "Tërheqje e përparme", "ar": "دفع أمامي", "it": "Anteriore"}', 1),
 ('drive', 'rwd', '{"en": "Rear-wheel drive", "sq": "Tërheqje e pasme", "ar": "دفع خلفي", "it": "Posteriore"}', 2),
 ('drive', 'awd', '{"en": "All-wheel drive (4x4)", "sq": "4x4", "ar": "دفع رباعي", "it": "Integrale (4x4)"}', 3),
 ('plates', 'albanian', '{"en": "Albanian plates", "sq": "Targa shqiptare", "ar": "لوحات ألبانية", "it": "Targa albanese"}', 1),
 ('plates', 'foreign', '{"en": "Foreign plates", "sq": "Targa të huaja", "ar": "لوحات أجنبية", "it": "Targa estera"}', 2),
 ('plates', 'none', '{"en": "Not registered", "sq": "Pa targa", "ar": "غير مسجلة", "it": "Non immatricolato"}', 3),
 ('emission_class', 'euro3', '{"en": "Euro 3", "sq": "Euro 3", "ar": "Euro 3", "it": "Euro 3"}', 1),
 ('emission_class', 'euro4', '{"en": "Euro 4", "sq": "Euro 4", "ar": "Euro 4", "it": "Euro 4"}', 2),
 ('emission_class', 'euro5', '{"en": "Euro 5", "sq": "Euro 5", "ar": "Euro 5", "it": "Euro 5"}', 3),
 ('emission_class', 'euro6', '{"en": "Euro 6", "sq": "Euro 6", "ar": "Euro 6", "it": "Euro 6"}', 4),
 ('emission_class', 'zero', '{"en": "Zero emission", "sq": "Zero emission", "ar": "Zero emission", "it": "Zero emission"}', 5),
 ('car_features', 'navigation', '{"en": "Navigation", "sq": "Navigacion", "ar": "ملاحة", "it": "Navigatore"}', 1),
 ('car_features', 'rear_camera', '{"en": "Rear camera", "sq": "Kamera e pasme", "ar": "كاميرا خلفية", "it": "Retrocamera"}', 2),
 ('car_features', 'camera_360', '{"en": "360° camera", "sq": "Kamera 360°", "ar": "كاميرا 360°", "it": "Telecamera 360°"}', 3),
 ('car_features', 'parking_sensors', '{"en": "Parking sensors", "sq": "Sensorë parkimi", "ar": "حساسات ركن", "it": "Sensori di parcheggio"}', 4),
 ('car_features', 'cruise_control', '{"en": "Cruise control", "sq": "Kontroll i shpejtësisë", "ar": "مثبت سرعة", "it": "Cruise control"}', 5),
 ('car_features', 'adaptive_cruise', '{"en": "Adaptive cruise control", "sq": "Cruise adaptiv", "ar": "مثبت سرعة تكيفي", "it": "Cruise adattivo"}', 6),
 ('car_features', 'climate_control', '{"en": "Climate control", "sq": "Klimë automatike", "ar": "تكييف أوتوماتيكي", "it": "Climatizzatore automatico"}', 7),
 ('car_features', 'heated_seats', '{"en": "Heated seats", "sq": "Ulëse me ngrohje", "ar": "مقاعد مدفأة", "it": "Sedili riscaldati"}', 8),
 ('car_features', 'leather', '{"en": "Leather seats", "sq": "Ulëse lëkure", "ar": "مقاعد جلد", "it": "Sedili in pelle"}', 9),
 ('car_features', 'sunroof', '{"en": "Sunroof / panoramic roof", "sq": "Tavan panoramik", "ar": "فتحة سقف / سقف بانورامي", "it": "Tetto panoramico"}', 10),
 ('car_features', 'keyless', '{"en": "Keyless entry", "sq": "Pa çelës", "ar": "دخول بدون مفتاح", "it": "Keyless"}', 11),
 ('car_features', 'carplay', '{"en": "Apple CarPlay / Android Auto", "sq": "Apple CarPlay / Android Auto", "ar": "Apple CarPlay / Android Auto", "it": "Apple CarPlay / Android Auto"}', 12),
 ('car_features', 'bluetooth', '{"en": "Bluetooth", "sq": "Bluetooth", "ar": "بلوتوث", "it": "Bluetooth"}', 13),
 ('car_features', 'led_lights', '{"en": "LED headlights", "sq": "Drita LED", "ar": "مصابيح LED", "it": "Fari LED"}', 14),
 ('car_features', 'alloy_wheels', '{"en": "Alloy wheels", "sq": "Goma alumini", "ar": "جنوط ألمنيوم", "it": "Cerchi in lega"}', 15),
 ('car_features', 'tow_bar', '{"en": "Tow bar", "sq": "Gremç", "ar": "وصلة قطر", "it": "Gancio traino"}', 16),
 ('car_features', 'lane_assist', '{"en": "Lane assist", "sq": "Asistent korsie", "ar": "مساعد المسار", "it": "Mantenimento corsia"}', 17),
 ('car_features', 'blind_spot', '{"en": "Blind-spot monitor", "sq": "Monitor i pikës së verbër", "ar": "مراقبة النقطة العمياء", "it": "Monitoraggio angolo cieco"}', 18);
INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n, sort_order)
SELECT a.id, o.val, o.label, o.sort FROM _o15 o JOIN catalog.attribute_definitions a ON a.key = o.attr
 WHERE NOT EXISTS (SELECT 1 FROM catalog.attribute_options x WHERE x.attribute_id = a.id AND x.value_key = o.val
                     AND x.parent_option_id IS NULL);

CREATE TEMP TABLE _w15 (path text, attr text, req bool, filt bool, widget text, srch bool, card bool, grp text, sort int, txs text[]) ON COMMIT DROP;
INSERT INTO _w15 VALUES
 ('real_estate.residential', 'parking_type', false, true, 'multi_select', false, true, 'features', 20, NULL::text[]),
 ('real_estate.residential', 'parking_spaces', false, false, NULL, false, false, 'features', 21, NULL::text[]),
 ('real_estate.residential', 'air_conditioning', false, true, 'toggle', false, false, 'features', 22, NULL::text[]),
 ('real_estate.residential', 'has_terrace', false, true, 'toggle', false, false, 'features', 23, NULL::text[]),
 ('real_estate.residential', 'has_garden', false, true, 'toggle', false, false, 'features', 24, NULL::text[]),
 ('real_estate.residential', 'has_pool', false, true, 'toggle', false, false, 'features', 25, NULL::text[]),
 ('real_estate.residential', 'has_storage', false, false, NULL, false, false, 'features', 26, NULL::text[]),
 ('real_estate.residential', 'kitchen_type', false, false, NULL, false, false, 'details', 27, NULL::text[]),
 ('real_estate.residential', 'orientation', false, false, NULL, false, false, 'details', 28, NULL::text[]),
 ('real_estate.residential', 'rooms_total', false, false, NULL, false, false, 'basics', 29, NULL::text[]),
 ('real_estate.residential', 'building_features', false, true, 'multi_select', true, false, 'features', 30, NULL::text[]),
 ('real_estate.residential', 'pets_allowed', false, true, 'toggle', false, false, 'rental', 31, '{rent_long,rent_short}'::text[]),
 ('real_estate.residential', 'utilities_included', false, true, 'toggle', false, false, 'rental', 32, '{rent_long}'::text[]),
 ('real_estate.residential', 'deposit_months', false, false, NULL, false, false, 'rental', 33, '{rent_long}'::text[]),
 ('real_estate.residential', 'min_lease_months', false, true, 'select', false, false, 'rental', 34, '{rent_long}'::text[]),
 ('real_estate.residential', 'available_from', false, false, NULL, false, false, 'rental', 35, '{rent_long,sale}'::text[]),
 ('real_estate.commercial', 'has_elevator', false, true, 'toggle', false, false, 'features', 10, NULL::text[]),
 ('real_estate.commercial', 'parking_type', false, true, 'multi_select', false, false, 'features', 11, NULL::text[]),
 ('real_estate.commercial', 'air_conditioning', false, true, 'toggle', false, false, 'features', 12, NULL::text[]),
 ('real_estate.commercial', 'building_features', false, true, 'multi_select', true, false, 'features', 13, NULL::text[]),
 ('real_estate.commercial', 'available_from', false, false, NULL, false, false, 'details', 14, NULL::text[]),
 ('real_estate.commercial', 'year_built', false, true, 'range', false, false, 'details', 15, NULL::text[]),
 ('real_estate.commercial', 'bathrooms', false, false, NULL, false, false, 'details', 16, NULL::text[]),
 ('vehicles', 'vehicle_condition', false, true, 'multi_select', true, true, 'basics', 0, NULL::text[]),
 ('vehicles', 'previous_owners', false, false, NULL, false, false, 'history', 20, '{sale}'::text[]),
 ('vehicles', 'service_history', false, true, 'toggle', false, false, 'history', 21, '{sale}'::text[]),
 ('vehicles', 'accident_free', false, true, 'toggle', false, false, 'history', 22, '{sale}'::text[]),
 ('vehicles', 'plates', false, true, 'multi_select', false, false, 'history', 23, NULL::text[]),
 ('vehicles', 'registered_until', false, false, NULL, false, false, 'history', 24, NULL::text[]),
 ('vehicles', 'warranty', false, true, 'toggle', false, false, 'history', 25, '{sale}'::text[]),
 ('vehicles', 'emission_class', false, true, 'multi_select', false, false, 'details', 26, NULL::text[]),
 ('vehicles', 'min_driver_age', false, false, NULL, false, false, 'rental', 30, '{rent_short,rent_long}'::text[]),
 ('vehicles', 'km_limit_per_day', false, false, NULL, false, false, 'rental', 31, '{rent_short,rent_long}'::text[]),
 ('vehicles', 'insurance_included', false, true, 'toggle', false, false, 'rental', 32, '{rent_short,rent_long}'::text[]),
 ('vehicles', 'with_driver', false, true, 'toggle', false, false, 'rental', 33, '{rent_short,rent_long}'::text[]),
 ('vehicles', 'rental_deposit', false, false, NULL, false, false, 'rental', 34, '{rent_short,rent_long}'::text[]),
 ('vehicles.cars', 'drive', false, true, 'multi_select', false, false, 'details', 15, NULL::text[]),
 ('vehicles.cars', 'seats', false, true, 'select', false, false, 'details', 16, NULL::text[]),
 ('vehicles.cars', 'car_features', false, true, 'multi_select', true, false, 'equipment', 17, NULL::text[]),
 ('vehicles.electric_vehicles', 'drive', false, true, 'multi_select', false, false, 'details', 15, NULL::text[]),
 ('vehicles.electric_vehicles', 'seats', false, true, 'select', false, false, 'details', 16, NULL::text[]),
 ('vehicles.electric_vehicles', 'car_features', false, true, 'multi_select', true, false, 'equipment', 17, NULL::text[]),
 ('vehicles.commercial_vehicles', 'drive', false, true, 'multi_select', false, false, 'details', 15, NULL::text[]),
 ('vehicles.commercial_vehicles', 'seats', false, true, 'select', false, false, 'details', 16, NULL::text[]),
 ('vehicles.commercial_vehicles', 'car_features', false, true, 'multi_select', true, false, 'equipment', 17, NULL::text[]),
 ('vehicles.electric_vehicles', 'doors', false, true, 'select', false, false, 'details', 18, NULL::text[]),
 ('vehicles.motorcycles', 'power_kw', false, true, 'range', false, false, 'details', 12, NULL::text[]);
INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order,
   applies_to_transaction_types)
SELECT c.id, a.id, w.req, w.filt, w.widget, w.srch, w.card, w.grp, w.sort, w.txs
  FROM _w15 w JOIN catalog.categories c ON c.path = w.path::ltree JOIN catalog.attribute_definitions a ON a.key = w.attr
ON CONFLICT (category_id, attribute_id) DO NOTHING;

-- Existing yes/no parking stays for old listings; the richer "Parking" field replaces it in forms and filters.
UPDATE catalog.category_attributes ca SET is_filterable = false, filter_widget = NULL, form_group = 'legacy', sort_order = 999
  FROM catalog.attribute_definitions a, catalog.categories c
 WHERE ca.attribute_id = a.id AND a.key = 'has_parking' AND ca.category_id = c.id AND c.path = 'real_estate.residential';

-- Elevator is one of the first things people filter by: show it on the card.
UPDATE catalog.category_attributes ca SET show_in_card = true
  FROM catalog.attribute_definitions a WHERE ca.attribute_id = a.id AND a.key IN ('has_elevator');

-- Photos per listing by plan (free plans: 4). -1 = no limit (still capped by listing.max_images).
UPDATE payment.plans SET entitlements = entitlements || jsonb_build_object('photos_per_listing',
  CASE key WHEN 'free' THEN 4 WHEN 'business_free' THEN 4 WHEN 'pro' THEN 20 WHEN 'business' THEN 30 WHEN 'business_max' THEN 40 ELSE 4 END)
 WHERE NOT entitlements ? 'photos_per_listing';

-- Nearby places --------------------------------------------------------------------------
CREATE UNIQUE INDEX IF NOT EXISTS ux_poi_source ON geo.points_of_interest (source, source_ref) WHERE source_ref IS NOT NULL;

CREATE TABLE IF NOT EXISTS listing.nearby (
  listing_id   uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  point_hash   text NOT NULL,          -- recomputed when the public point moves
  items        jsonb NOT NULL,         -- [{kind, name, distance_m, walk_min, lat, lng}]
  computed_at  timestamptz NOT NULL DEFAULT now()
);

INSERT INTO admin.settings (key, value, description) VALUES
 ('nearby.radius_m', '1500', 'How far around a listing to look for transport stops, schools, hospitals and shops'),
 ('nearby.osm_enabled', 'true', 'Fill missing nearby places from OpenStreetMap (Overpass API)')
ON CONFLICT (key) DO NOTHING;
