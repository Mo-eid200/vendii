-- =============================================================================
-- VENDII — 0004 Reference data for Phase 1 (Real Estate + Vehicles, Albania)
-- Workflows, category tree, attribute dictionary, locations, ledger chart,
-- staff roles, platform settings, feature flags, promotion packages.
-- Category JSON Schemas are NOT written here: `vendii catalog publish` compiles them
-- from these rows (see backend/src/vendii/modules/catalog/compiler.py).
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Workflows (state machines as data)
-- -----------------------------------------------------------------------------
INSERT INTO catalog.workflow_definitions (key, version, is_active, definition) VALUES
('real_estate_sale', 1, true, $${
  "initial": "agreed",
  "terminal": ["completed", "cancelled"],
  "states": ["agreed","reservation_pending","reserved","due_diligence","contract_signing","completed","cancelled","disputed"],
  "transitions": [
    {"from":"agreed","to":"reservation_pending","event":"request_reservation","actor":["buyer","broker"]},
    {"from":"agreed","to":"due_diligence","event":"skip_reservation","actor":["seller","broker"]},
    {"from":"reservation_pending","to":"reserved","event":"deposit_captured","actor":["system"]},
    {"from":"reservation_pending","to":"agreed","event":"deposit_failed","actor":["system"]},
    {"from":"reserved","to":"due_diligence","event":"start_due_diligence","actor":["buyer","seller","broker"]},
    {"from":"due_diligence","to":"contract_signing","event":"documents_complete","actor":["seller","broker"],"guard":"required_documents_uploaded"},
    {"from":"contract_signing","to":"completed","event":"all_signed","actor":["system"],"guard":"agreement_fully_signed"},
    {"from":"*","to":"cancelled","event":"cancel","actor":["buyer","seller","broker","platform"]},
    {"from":"*","to":"disputed","event":"open_dispute","actor":["buyer","seller"]},
    {"from":"disputed","to":"cancelled","event":"resolve_cancel","actor":["platform"]},
    {"from":"disputed","to":"completed","event":"resolve_complete","actor":["platform"]}
  ]
}$$::jsonb),
('real_estate_rent_long', 1, true, $${
  "initial": "agreed",
  "terminal": ["completed", "cancelled"],
  "states": ["agreed","agreement_draft","agreement_signed","deposit_paid","active_lease","completed","cancelled","disputed"],
  "transitions": [
    {"from":"agreed","to":"agreement_draft","event":"draft_agreement","actor":["seller","broker"]},
    {"from":"agreement_draft","to":"agreement_signed","event":"all_signed","actor":["system"],"guard":"agreement_fully_signed"},
    {"from":"agreement_signed","to":"deposit_paid","event":"deposit_captured","actor":["system"]},
    {"from":"deposit_paid","to":"active_lease","event":"handover_done","actor":["seller","broker"]},
    {"from":"active_lease","to":"completed","event":"lease_ended","actor":["seller","buyer","system"]},
    {"from":"*","to":"cancelled","event":"cancel","actor":["buyer","seller","broker","platform"]},
    {"from":"*","to":"disputed","event":"open_dispute","actor":["buyer","seller"]},
    {"from":"disputed","to":"cancelled","event":"resolve_cancel","actor":["platform"]},
    {"from":"disputed","to":"completed","event":"resolve_complete","actor":["platform"]}
  ]
}$$::jsonb),
('short_term_stay', 1, true, $${
  "initial": "requested",
  "terminal": ["completed", "cancelled", "declined", "no_show"],
  "states": ["requested","awaiting_payment","confirmed","checked_in","completed","cancelled","declined","no_show"],
  "transitions": [
    {"from":"requested","to":"awaiting_payment","event":"accept","actor":["seller","system"]},
    {"from":"requested","to":"declined","event":"decline","actor":["seller"]},
    {"from":"awaiting_payment","to":"confirmed","event":"payment_captured","actor":["system"]},
    {"from":"awaiting_payment","to":"cancelled","event":"hold_expired","actor":["system"]},
    {"from":"confirmed","to":"checked_in","event":"check_in","actor":["seller","buyer"]},
    {"from":"confirmed","to":"no_show","event":"mark_no_show","actor":["seller"]},
    {"from":"checked_in","to":"completed","event":"check_out","actor":["seller","buyer","system"]},
    {"from":"requested","to":"cancelled","event":"cancel","actor":["buyer"]},
    {"from":"confirmed","to":"cancelled","event":"cancel","actor":["buyer","seller","platform"]}
  ]
}$$::jsonb),
('vehicle_sale', 1, true, $${
  "initial": "agreed",
  "terminal": ["completed", "cancelled"],
  "states": ["agreed","inspection","payment_pending","handover","completed","cancelled","disputed"],
  "transitions": [
    {"from":"agreed","to":"inspection","event":"schedule_inspection","actor":["buyer","seller"]},
    {"from":"agreed","to":"payment_pending","event":"skip_inspection","actor":["buyer"]},
    {"from":"inspection","to":"payment_pending","event":"inspection_passed","actor":["buyer"]},
    {"from":"inspection","to":"cancelled","event":"inspection_failed","actor":["buyer"]},
    {"from":"payment_pending","to":"handover","event":"payment_confirmed","actor":["seller","system"]},
    {"from":"handover","to":"completed","event":"ownership_transferred","actor":["buyer","seller"],"guard":"registration_document_uploaded"},
    {"from":"*","to":"cancelled","event":"cancel","actor":["buyer","seller","platform"]},
    {"from":"*","to":"disputed","event":"open_dispute","actor":["buyer","seller"]},
    {"from":"disputed","to":"cancelled","event":"resolve_cancel","actor":["platform"]},
    {"from":"disputed","to":"completed","event":"resolve_complete","actor":["platform"]}
  ]
}$$::jsonb);

-- -----------------------------------------------------------------------------
-- Category tree
-- -----------------------------------------------------------------------------
CREATE TEMP TABLE _cat (path text, sector text, slug text, depth int, leaf bool, name jsonb, icon text, sort int) ON COMMIT DROP;
INSERT INTO _cat VALUES
 ('real_estate',                         'real_estate','real_estate',        1,false,'{"en":"Real Estate","sq":"Pasuri të paluajtshme","ar":"عقارات","it":"Immobili"}','building',1),
 ('real_estate.residential',             'real_estate','residential',        2,false,'{"en":"Residential","sq":"Banimi","ar":"سكني","it":"Residenziale"}','home',1),
 ('real_estate.residential.apartments',  'real_estate','apartments',         3,true, '{"en":"Apartments","sq":"Apartamente","ar":"شقق","it":"Appartamenti"}','building-2',1),
 ('real_estate.residential.houses',      'real_estate','houses',             3,true, '{"en":"Houses","sq":"Shtëpi","ar":"منازل","it":"Case"}','house',2),
 ('real_estate.residential.villas',      'real_estate','villas',             3,true, '{"en":"Villas","sq":"Vila","ar":"فلل","it":"Ville"}','castle',3),
 ('real_estate.residential.rooms',       'real_estate','rooms',              3,true, '{"en":"Rooms","sq":"Dhoma","ar":"غرف","it":"Stanze"}','bed',4),
 ('real_estate.commercial',              'real_estate','commercial',         2,false,'{"en":"Commercial","sq":"Komerciale","ar":"تجاري","it":"Commerciale"}','store',2),
 ('real_estate.commercial.offices',      'real_estate','offices',            3,true, '{"en":"Offices","sq":"Zyra","ar":"مكاتب","it":"Uffici"}','briefcase',1),
 ('real_estate.commercial.shops',        'real_estate','shops',              3,true, '{"en":"Shops","sq":"Dyqane","ar":"محلات","it":"Negozi"}','shopping-bag',2),
 ('real_estate.commercial.warehouses',   'real_estate','warehouses',         3,true, '{"en":"Warehouses","sq":"Magazina","ar":"مستودعات","it":"Magazzini"}','warehouse',3),
 ('real_estate.land',                    'real_estate','land',               2,true, '{"en":"Land","sq":"Toka","ar":"أراضي","it":"Terreni"}','trees',3),
 ('vehicles',                            'vehicles','vehicles',              1,false,'{"en":"Vehicles","sq":"Automjete","ar":"مركبات","it":"Veicoli"}','car',2),
 ('vehicles.cars',                       'vehicles','cars',                  2,true, '{"en":"Cars","sq":"Makina","ar":"سيارات","it":"Auto"}','car-front',1),
 ('vehicles.electric_vehicles',          'vehicles','electric_vehicles',     2,false,'{"en":"Electric vehicles","sq":"Automjete elektrike","ar":"مركبات كهربائية","it":"Veicoli elettrici"}','zap',2),
 ('vehicles.electric_vehicles.electric_cars','vehicles','electric_cars',     3,true, '{"en":"Electric cars","sq":"Makina elektrike","ar":"سيارات كهربائية","it":"Auto elettriche"}','plug-zap',1),
 ('vehicles.motorcycles',                'vehicles','motorcycles',           2,true, '{"en":"Motorcycles","sq":"Motoçikleta","ar":"دراجات نارية","it":"Moto"}','bike',3),
 ('vehicles.commercial_vehicles',        'vehicles','commercial_vehicles',   2,true, '{"en":"Vans & trucks","sq":"Furgona & kamionë","ar":"شاحنات وفانات","it":"Furgoni e camion"}','truck',4);

INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT c.sector, NULL, c.slug, c.path::ltree, c.depth, c.name, c.icon, c.leaf, c.sort
  FROM _cat c WHERE c.depth = 1;
INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT c.sector, p.id, c.slug, c.path::ltree, c.depth, c.name, c.icon, c.leaf, c.sort
  FROM _cat c JOIN catalog.categories p ON p.path = subpath(c.path::ltree, 0, c.depth - 1)
 WHERE c.depth = 2;
INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT c.sector, p.id, c.slug, c.path::ltree, c.depth, c.name, c.icon, c.leaf, c.sort
  FROM _cat c JOIN catalog.categories p ON p.path = subpath(c.path::ltree, 0, c.depth - 1)
 WHERE c.depth = 3;

-- -----------------------------------------------------------------------------
-- Attribute dictionary (keys are stable forever)
-- -----------------------------------------------------------------------------
INSERT INTO catalog.attribute_definitions (key, data_type, unit_kind, canonical_unit, label_i18n, validation, options_source, is_pii) VALUES
 -- real estate
 ('area_m2',       'measure','area','m2',  '{"en":"Living area","sq":"Sipërfaqja","ar":"المساحة","it":"Superficie"}', '{"min":1,"max":100000}', NULL, false),
 ('land_area_m2',  'measure','area','m2',  '{"en":"Land area","sq":"Sipërfaqja e tokës","ar":"مساحة الأرض","it":"Superficie terreno"}', '{"min":1,"max":100000000}', NULL, false),
 ('bedrooms',      'integer',NULL,NULL,    '{"en":"Bedrooms","sq":"Dhoma gjumi","ar":"غرف النوم","it":"Camere"}', '{"min":0,"max":50}', NULL, false),
 ('bathrooms',     'integer',NULL,NULL,    '{"en":"Bathrooms","sq":"Banjo","ar":"الحمامات","it":"Bagni"}', '{"min":0,"max":20}', NULL, false),
 ('floor',         'integer',NULL,NULL,    '{"en":"Floor","sq":"Kati","ar":"الطابق","it":"Piano"}', '{"min":-3,"max":200}', NULL, false),
 ('total_floors',  'integer',NULL,NULL,    '{"en":"Floors in building","sq":"Kate gjithsej","ar":"عدد الطوابق","it":"Piani totali"}', '{"min":1,"max":200}', NULL, false),
 ('year_built',    'year',   NULL,NULL,    '{"en":"Year built","sq":"Viti i ndërtimit","ar":"سنة البناء","it":"Anno di costruzione"}', '{"min":1800,"max":2035}', NULL, false),
 ('furnishing',    'enum',   NULL,NULL,    '{"en":"Furnishing","sq":"Mobilimi","ar":"التأثيث","it":"Arredamento"}', '{}', 'attribute_options', false),
 ('heating',       'enum',   NULL,NULL,    '{"en":"Heating","sq":"Ngrohja","ar":"التدفئة","it":"Riscaldamento"}', '{}', 'attribute_options', false),
 ('condition',     'enum',   NULL,NULL,    '{"en":"Condition","sq":"Gjendja","ar":"الحالة","it":"Stato"}', '{}', 'attribute_options', false),
 ('energy_class',  'enum',   NULL,NULL,    '{"en":"Energy class","sq":"Klasa energjetike","ar":"فئة الطاقة","it":"Classe energetica"}', '{}', 'attribute_options', false),
 ('has_elevator',  'boolean',NULL,NULL,    '{"en":"Elevator","sq":"Ashensor","ar":"مصعد","it":"Ascensore"}', '{}', NULL, false),
 ('has_parking',   'boolean',NULL,NULL,    '{"en":"Parking","sq":"Parkim","ar":"موقف سيارات","it":"Parcheggio"}', '{}', NULL, false),
 ('has_balcony',   'boolean',NULL,NULL,    '{"en":"Balcony","sq":"Ballkon","ar":"شرفة","it":"Balcone"}', '{}', NULL, false),
 ('views',         'multi_enum',NULL,NULL, '{"en":"Views","sq":"Pamja","ar":"الإطلالة","it":"Vista"}', '{}', 'attribute_options', false),
 ('zoning',        'enum',   NULL,NULL,    '{"en":"Zoning","sq":"Destinacioni","ar":"تصنيف الأرض","it":"Destinazione"}', '{}', 'attribute_options', false),
 ('max_guests',    'integer',NULL,NULL,    '{"en":"Max guests","sq":"Mysafirë maks.","ar":"أقصى عدد ضيوف","it":"Ospiti max"}', '{"min":1,"max":50}', NULL, false),
 ('amenities',     'multi_enum',NULL,NULL, '{"en":"Amenities","sq":"Lehtësi","ar":"المرافق","it":"Servizi"}', '{}', 'attribute_options', false),
 ('ownership_doc', 'enum',   NULL,NULL,    '{"en":"Ownership document","sq":"Dokumenti i pronësisë","ar":"وثيقة الملكية","it":"Documento di proprietà"}', '{}', 'attribute_options', false),
 -- vehicles
 ('make',          'enum',   NULL,NULL,    '{"en":"Make","sq":"Marka","ar":"الماركة","it":"Marca"}', '{}', 'attribute_options', false),
 ('model',         'enum',   NULL,NULL,    '{"en":"Model","sq":"Modeli","ar":"الموديل","it":"Modello"}', '{}', 'attribute_options', false),
 ('year',          'year',   NULL,NULL,    '{"en":"Year","sq":"Viti","ar":"سنة الصنع","it":"Anno"}', '{"min":1950,"max":2027}', NULL, false),
 ('mileage_km',    'measure','distance','km','{"en":"Mileage","sq":"Kilometrazhi","ar":"عدد الكيلومترات","it":"Chilometraggio"}', '{"min":0,"max":2000000}', NULL, false),
 ('fuel_type',     'enum',   NULL,NULL,    '{"en":"Fuel","sq":"Karburanti","ar":"الوقود","it":"Carburante"}', '{}', 'attribute_options', false),
 ('transmission',  'enum',   NULL,NULL,    '{"en":"Transmission","sq":"Kambio","ar":"ناقل الحركة","it":"Cambio"}', '{}', 'attribute_options', false),
 ('body_type',     'enum',   NULL,NULL,    '{"en":"Body type","sq":"Karroceria","ar":"نوع الهيكل","it":"Carrozzeria"}', '{}', 'attribute_options', false),
 ('power_kw',      'measure','power','kW', '{"en":"Power","sq":"Fuqia","ar":"القوة","it":"Potenza"}', '{"min":1,"max":2000}', NULL, false),
 ('engine_cc',     'integer',NULL,NULL,    '{"en":"Engine size (cc)","sq":"Motori (cc)","ar":"سعة المحرك","it":"Cilindrata"}', '{"min":49,"max":10000}', NULL, false),
 ('battery_kwh',   'measure','energy','kWh','{"en":"Battery capacity","sq":"Kapaciteti i baterisë","ar":"سعة البطارية","it":"Capacità batteria"}', '{"min":1,"max":300}', NULL, false),
 ('range_km',      'measure','distance','km','{"en":"Range","sq":"Autonomia","ar":"المدى","it":"Autonomia"}', '{"min":1,"max":2000}', NULL, false),
 ('doors',         'integer',NULL,NULL,    '{"en":"Doors","sq":"Dyer","ar":"الأبواب","it":"Porte"}', '{"min":1,"max":6}', NULL, false),
 ('color',         'enum',   NULL,NULL,    '{"en":"Colour","sq":"Ngjyra","ar":"اللون","it":"Colore"}', '{}', 'attribute_options', false),
 ('customs_cleared','boolean',NULL,NULL,   '{"en":"Customs cleared","sq":"I zhdoganuar","ar":"مخلّص جمركياً","it":"Sdoganato"}', '{}', NULL, false),
 ('first_owner',   'boolean',NULL,NULL,    '{"en":"First owner","sq":"Pronari i parë","ar":"المالك الأول","it":"Primo proprietario"}', '{}', NULL, false),
 ('vin',           'text',   NULL,NULL,    '{"en":"VIN","sq":"Numri i shasisë","ar":"رقم الشاصي","it":"Numero di telaio"}', '{"pattern":"^[A-HJ-NPR-Z0-9]{17}$"}', NULL, true);

UPDATE catalog.attribute_definitions
   SET depends_on_attribute_id = (SELECT id FROM catalog.attribute_definitions WHERE key = 'make')
 WHERE key = 'model';

-- Options -----------------------------------------------------------------------
CREATE TEMP TABLE _opt (attr text, val text, label jsonb, sort int, parent text) ON COMMIT DROP;
INSERT INTO _opt VALUES
 ('furnishing','unfurnished','{"en":"Unfurnished","sq":"I pamobiluar","ar":"غير مفروش"}',1,NULL),
 ('furnishing','semi_furnished','{"en":"Semi-furnished","sq":"Gjysmë i mobiluar","ar":"نصف مفروش"}',2,NULL),
 ('furnishing','fully_furnished','{"en":"Fully furnished","sq":"I mobiluar plotësisht","ar":"مفروش بالكامل"}',3,NULL),
 ('heating','none','{"en":"None","sq":"Pa ngrohje","ar":"بدون"}',1,NULL),
 ('heating','central','{"en":"Central","sq":"Qendrore","ar":"مركزية"}',2,NULL),
 ('heating','autonomous','{"en":"Autonomous boiler","sq":"Autonome","ar":"مستقلة"}',3,NULL),
 ('heating','heat_pump','{"en":"Heat pump","sq":"Pompë nxehtësie","ar":"مضخة حرارية"}',4,NULL),
 ('heating','air_conditioning','{"en":"Air conditioning","sq":"Kondicioner","ar":"تكييف"}',5,NULL),
 ('heating','underfloor','{"en":"Underfloor","sq":"Nën dysheme","ar":"أرضية"}',6,NULL),
 ('condition','new','{"en":"New","sq":"E re","ar":"جديد"}',1,NULL),
 ('condition','renovated','{"en":"Renovated","sq":"E rinovuar","ar":"مجدد"}',2,NULL),
 ('condition','good','{"en":"Good","sq":"Në gjendje të mirë","ar":"جيد"}',3,NULL),
 ('condition','needs_renovation','{"en":"Needs renovation","sq":"Kërkon rinovim","ar":"يحتاج تجديد"}',4,NULL),
 ('condition','under_construction','{"en":"Under construction","sq":"Në ndërtim","ar":"قيد الإنشاء"}',5,NULL),
 ('energy_class','a','{"en":"A"}',1,NULL),('energy_class','b','{"en":"B"}',2,NULL),('energy_class','c','{"en":"C"}',3,NULL),
 ('energy_class','d','{"en":"D"}',4,NULL),('energy_class','e','{"en":"E"}',5,NULL),('energy_class','f','{"en":"F"}',6,NULL),
 ('energy_class','g','{"en":"G"}',7,NULL),
 ('views','sea','{"en":"Sea","sq":"Det","ar":"بحر"}',1,NULL),
 ('views','city','{"en":"City","sq":"Qytet","ar":"مدينة"}',2,NULL),
 ('views','mountain','{"en":"Mountain","sq":"Mal","ar":"جبل"}',3,NULL),
 ('views','park','{"en":"Park","sq":"Park","ar":"حديقة"}',4,NULL),
 ('zoning','residential','{"en":"Residential","sq":"Banimi","ar":"سكني"}',1,NULL),
 ('zoning','agricultural','{"en":"Agricultural","sq":"Bujqësore","ar":"زراعي"}',2,NULL),
 ('zoning','commercial','{"en":"Commercial","sq":"Komerciale","ar":"تجاري"}',3,NULL),
 ('zoning','industrial','{"en":"Industrial","sq":"Industriale","ar":"صناعي"}',4,NULL),
 ('zoning','tourism','{"en":"Tourism","sq":"Turistike","ar":"سياحي"}',5,NULL),
 ('amenities','wifi','{"en":"Wi-Fi","sq":"Wi-Fi","ar":"واي فاي"}',1,NULL),
 ('amenities','air_conditioning','{"en":"Air conditioning","sq":"Kondicioner","ar":"تكييف"}',2,NULL),
 ('amenities','kitchen','{"en":"Kitchen","sq":"Kuzhinë","ar":"مطبخ"}',3,NULL),
 ('amenities','washer','{"en":"Washer","sq":"Lavatriçe","ar":"غسالة"}',4,NULL),
 ('amenities','pool','{"en":"Pool","sq":"Pishinë","ar":"مسبح"}',5,NULL),
 ('amenities','workspace','{"en":"Workspace","sq":"Hapësirë pune","ar":"مكان عمل"}',6,NULL),
 ('ownership_doc','certificate','{"en":"Ownership certificate","sq":"Certifikatë pronësie","ar":"شهادة ملكية"}',1,NULL),
 ('ownership_doc','legalization_pending','{"en":"Legalization in progress","sq":"Në proces legalizimi","ar":"قيد التقنين"}',2,NULL),
 ('ownership_doc','developer_contract','{"en":"Developer contract","sq":"Kontratë me ndërtuesin","ar":"عقد مع المطور"}',3,NULL),
 ('fuel_type','petrol','{"en":"Petrol","sq":"Benzinë","ar":"بنزين"}',1,NULL),
 ('fuel_type','diesel','{"en":"Diesel","sq":"Naftë","ar":"ديزل"}',2,NULL),
 ('fuel_type','hybrid','{"en":"Hybrid","sq":"Hibrid","ar":"هجين"}',3,NULL),
 ('fuel_type','plugin_hybrid','{"en":"Plug-in hybrid","sq":"Hibrid plug-in","ar":"هجين قابل للشحن"}',4,NULL),
 ('fuel_type','electric','{"en":"Electric","sq":"Elektrik","ar":"كهربائي"}',5,NULL),
 ('fuel_type','lpg','{"en":"LPG","sq":"Gaz","ar":"غاز"}',6,NULL),
 ('transmission','manual','{"en":"Manual","sq":"Manuale","ar":"يدوي"}',1,NULL),
 ('transmission','automatic','{"en":"Automatic","sq":"Automatike","ar":"أوتوماتيك"}',2,NULL),
 ('body_type','sedan','{"en":"Sedan","sq":"Sedan","ar":"سيدان"}',1,NULL),
 ('body_type','hatchback','{"en":"Hatchback","sq":"Hatchback","ar":"هاتشباك"}',2,NULL),
 ('body_type','suv','{"en":"SUV","sq":"SUV","ar":"دفع رباعي"}',3,NULL),
 ('body_type','wagon','{"en":"Estate","sq":"Karavan","ar":"ستيشن"}',4,NULL),
 ('body_type','coupe','{"en":"Coupé","sq":"Kupe","ar":"كوبيه"}',5,NULL),
 ('body_type','convertible','{"en":"Convertible","sq":"Kabriolet","ar":"مكشوفة"}',6,NULL),
 ('body_type','van','{"en":"Van","sq":"Furgon","ar":"فان"}',7,NULL),
 ('body_type','pickup','{"en":"Pickup","sq":"Pickup","ar":"بيك أب"}',8,NULL),
 ('color','black','{"en":"Black","sq":"E zezë","ar":"أسود"}',1,NULL),
 ('color','white','{"en":"White","sq":"E bardhë","ar":"أبيض"}',2,NULL),
 ('color','silver','{"en":"Silver","sq":"Argjendi","ar":"فضي"}',3,NULL),
 ('color','grey','{"en":"Grey","sq":"Gri","ar":"رمادي"}',4,NULL),
 ('color','blue','{"en":"Blue","sq":"Blu","ar":"أزرق"}',5,NULL),
 ('color','red','{"en":"Red","sq":"E kuqe","ar":"أحمر"}',6,NULL),
 ('color','other','{"en":"Other","sq":"Tjetër","ar":"أخرى"}',9,NULL),
 ('make','mercedes_benz','{"en":"Mercedes-Benz"}',1,NULL),
 ('make','volkswagen','{"en":"Volkswagen"}',2,NULL),
 ('make','bmw','{"en":"BMW"}',3,NULL),
 ('make','audi','{"en":"Audi"}',4,NULL),
 ('make','toyota','{"en":"Toyota"}',5,NULL),
 ('make','tesla','{"en":"Tesla"}',6,NULL),
 ('model','c_class','{"en":"C-Class"}',1,'mercedes_benz'),
 ('model','e_class','{"en":"E-Class"}',2,'mercedes_benz'),
 ('model','golf','{"en":"Golf"}',1,'volkswagen'),
 ('model','passat','{"en":"Passat"}',2,'volkswagen'),
 ('model','id_4','{"en":"ID.4"}',3,'volkswagen'),
 ('model','x5','{"en":"X5"}',1,'bmw'),
 ('model','series_3','{"en":"3 Series"}',2,'bmw'),
 ('model','a4','{"en":"A4"}',1,'audi'),
 ('model','q5','{"en":"Q5"}',2,'audi'),
 ('model','corolla','{"en":"Corolla"}',1,'toyota'),
 ('model','rav4','{"en":"RAV4"}',2,'toyota'),
 ('model','model_3','{"en":"Model 3"}',1,'tesla'),
 ('model','model_y','{"en":"Model Y"}',2,'tesla');

-- Two passes: a statement cannot see rows it inserts itself, so parents go first.
INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n, sort_order)
SELECT a.id, o.val, o.label, o.sort
  FROM _opt o JOIN catalog.attribute_definitions a ON a.key = o.attr
 WHERE o.parent IS NULL;

INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n, sort_order, parent_option_id)
SELECT a.id, o.val, o.label, o.sort, po.id
  FROM _opt o
  JOIN catalog.attribute_definitions a  ON a.key = o.attr
  JOIN catalog.attribute_definitions pa ON pa.id = a.depends_on_attribute_id
  JOIN catalog.attribute_options po     ON po.attribute_id = pa.id AND po.value_key = o.parent
 WHERE o.parent IS NOT NULL;

-- Category ↔ attribute wiring -----------------------------------------------------
-- (category path, attribute key, required, filterable, widget, searchable, card, group, sort, transaction types)
CREATE TEMP TABLE _ca (cat text, attr text, req bool, filt bool, widget text, srch bool, card bool, grp text, sort int, tx text[]) ON COMMIT DROP;
INSERT INTO _ca VALUES
 ('real_estate.residential','area_m2',     true, true, 'range',       false,true, 'basics',  1,NULL),
 ('real_estate.residential','bedrooms',    true, true, 'select',      false,true, 'basics',  2,NULL),
 ('real_estate.residential','bathrooms',   false,true, 'select',      false,true, 'basics',  3,NULL),
 ('real_estate.residential','floor',       false,true, 'range',       false,false,'details', 4,NULL),
 ('real_estate.residential','total_floors',false,false,NULL,          false,false,'details', 5,NULL),
 ('real_estate.residential','year_built',  false,true, 'range',       false,false,'details', 6,NULL),
 ('real_estate.residential','condition',   false,true, 'multi_select',true, false,'details', 7,NULL),
 ('real_estate.residential','furnishing',  false,true, 'multi_select',true, true, 'details', 8,NULL),
 ('real_estate.residential','heating',     false,true, 'multi_select',false,false,'features',9,NULL),
 ('real_estate.residential','energy_class',false,false,NULL,          false,false,'features',10,NULL),
 ('real_estate.residential','has_elevator',false,true, 'toggle',      false,false,'features',11,NULL),
 ('real_estate.residential','has_parking', false,true, 'toggle',      false,false,'features',12,NULL),
 ('real_estate.residential','has_balcony', false,true, 'toggle',      false,false,'features',13,NULL),
 ('real_estate.residential','views',       false,true, 'multi_select',true, false,'features',14,NULL),
 ('real_estate.residential','ownership_doc',false,true,'select',      false,false,'details', 15,'{sale}'),
 ('real_estate.residential','max_guests',  true, true, 'select',      false,true, 'basics',  16,'{rent_short}'),
 ('real_estate.residential','amenities',   false,true, 'multi_select',true, false,'features',17,'{rent_short}'),
 ('real_estate.commercial', 'area_m2',     true, true, 'range',       false,true, 'basics',  1,NULL),
 ('real_estate.commercial', 'floor',       false,true, 'range',       false,false,'details', 2,NULL),
 ('real_estate.commercial', 'condition',   false,true, 'multi_select',true, false,'details', 3,NULL),
 ('real_estate.commercial', 'has_parking', false,true, 'toggle',      false,false,'features',4,NULL),
 ('real_estate.commercial', 'ownership_doc',false,true,'select',      false,false,'details', 5,'{sale}'),
 ('real_estate.land',       'land_area_m2',true, true, 'range',       false,true, 'basics',  1,NULL),
 ('real_estate.land',       'zoning',      true, true, 'multi_select',true, true, 'basics',  2,NULL),
 ('real_estate.land',       'ownership_doc',false,true,'select',      false,false,'details', 3,NULL),
 ('vehicles',               'make',        true, true, 'select',      true, true, 'basics',  1,NULL),
 ('vehicles',               'model',       true, true, 'select',      true, true, 'basics',  2,NULL),
 ('vehicles',               'year',        true, true, 'range',       false,true, 'basics',  3,NULL),
 ('vehicles',               'mileage_km',  true, true, 'range',       false,true, 'basics',  4,NULL),
 ('vehicles',               'fuel_type',   true, true, 'multi_select',true, true, 'basics',  5,NULL),
 ('vehicles',               'transmission',true, true, 'multi_select',false,true, 'basics',  6,NULL),
 ('vehicles',               'color',       false,true, 'multi_select',false,false,'details', 7,NULL),
 ('vehicles',               'customs_cleared',false,true,'toggle',    false,false,'details', 8,NULL),
 ('vehicles',               'first_owner', false,true, 'toggle',      false,false,'details', 9,NULL),
 ('vehicles',               'vin',         false,false,NULL,          false,false,'details', 10,NULL),
 ('vehicles.cars',          'body_type',   false,true, 'multi_select',true, false,'details', 11,NULL),
 ('vehicles.cars',          'doors',       false,true, 'select',      false,false,'details', 12,NULL),
 ('vehicles.cars',          'power_kw',    false,true, 'range',       false,false,'details', 13,NULL),
 ('vehicles.electric_vehicles','body_type',false,true, 'multi_select',true, false,'details', 11,NULL),
 ('vehicles.electric_vehicles','power_kw', false,true, 'range',       false,false,'details', 12,NULL),
 ('vehicles.electric_vehicles','battery_kwh',true,true,'range',       false,true, 'basics',  13,NULL),
 ('vehicles.electric_vehicles','range_km', false,true, 'range',       false,true, 'basics',  14,NULL),
 ('vehicles.motorcycles',   'engine_cc',   false,true, 'range',       false,true, 'details', 11,NULL),
 ('vehicles.commercial_vehicles','body_type',false,true,'multi_select',true,false,'details', 11,NULL),
 ('vehicles.commercial_vehicles','power_kw',false,true,'range',       false,false,'details', 12,NULL);

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card,
   form_group, sort_order, applies_to_transaction_types)
SELECT c.id, a.id, x.req, x.filt, x.widget, x.srch, x.card, x.grp, x.sort, x.tx
  FROM _ca x
  JOIN catalog.categories c ON c.path = x.cat::ltree
  JOIN catalog.attribute_definitions a ON a.key = x.attr;

-- Electric cars are always electric: override fuel_type validation at that node.
INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, form_group, sort_order, validation_override)
SELECT c.id, a.id, true, false, NULL, 'basics', 5, '{"enum":["electric"],"default":"electric"}'
  FROM catalog.categories c, catalog.attribute_definitions a
 WHERE c.path = 'vehicles.electric_vehicles' AND a.key = 'fuel_type';

-- Transaction types per leaf category -------------------------------------------
INSERT INTO catalog.category_transaction_types (category_id, transaction_type, workflow_key)
SELECT c.id, t.tx, t.wf
  FROM catalog.categories c
  JOIN (VALUES
    ('real_estate.residential.apartments','sale','real_estate_sale'),
    ('real_estate.residential.apartments','rent_long','real_estate_rent_long'),
    ('real_estate.residential.apartments','rent_short','short_term_stay'),
    ('real_estate.residential.houses','sale','real_estate_sale'),
    ('real_estate.residential.houses','rent_long','real_estate_rent_long'),
    ('real_estate.residential.houses','rent_short','short_term_stay'),
    ('real_estate.residential.villas','sale','real_estate_sale'),
    ('real_estate.residential.villas','rent_long','real_estate_rent_long'),
    ('real_estate.residential.villas','rent_short','short_term_stay'),
    ('real_estate.residential.rooms','rent_long','real_estate_rent_long'),
    ('real_estate.residential.rooms','rent_short','short_term_stay'),
    ('real_estate.commercial.offices','sale','real_estate_sale'),
    ('real_estate.commercial.offices','rent_long','real_estate_rent_long'),
    ('real_estate.commercial.shops','sale','real_estate_sale'),
    ('real_estate.commercial.shops','rent_long','real_estate_rent_long'),
    ('real_estate.commercial.warehouses','sale','real_estate_sale'),
    ('real_estate.commercial.warehouses','rent_long','real_estate_rent_long'),
    ('real_estate.land','sale','real_estate_sale'),
    ('vehicles.cars','sale','vehicle_sale'),
    ('vehicles.electric_vehicles.electric_cars','sale','vehicle_sale'),
    ('vehicles.motorcycles','sale','vehicle_sale'),
    ('vehicles.commercial_vehicles','sale','vehicle_sale')
  ) AS t(path, tx, wf) ON c.path = t.path::ltree;

-- -----------------------------------------------------------------------------
-- Locations (Albania). Centroids/boundaries are loaded later from OSM by
-- `vendii geo import-osm`; text search works without them.
-- -----------------------------------------------------------------------------
CREATE TEMP TABLE _loc (path text, level text, name jsonb, aliases text[], popular bool, sort int) ON COMMIT DROP;
INSERT INTO _loc VALUES
 ('al.tirana',                       'region',      '{"sq":"Qarku Tiranë","en":"Tirana County"}', '{}', false, 1),
 ('al.tirana.tirana',                'city',        '{"sq":"Tiranë","en":"Tirana","it":"Tirana","ar":"تيرانا"}', '{Tirane,Tirona,Tirana}', true, 1),
 ('al.tirana.tirana.blloku',         'neighborhood','{"sq":"Blloku","en":"Blloku"}', '{Bllok,Block,"Ish-Blloku"}', true, 1),
 ('al.tirana.tirana.komuna_parisit', 'neighborhood','{"sq":"Komuna e Parisit","en":"Komuna e Parisit"}', '{"Komuna Parisit","Paris Commune"}', true, 2),
 ('al.tirana.tirana.myslym_shyri',   'neighborhood','{"sq":"Myslym Shyri","en":"Myslym Shyri"}', '{"Myslym Shyr"}', false, 3),
 ('al.tirana.tirana.astiri',         'neighborhood','{"sq":"Astiri","en":"Astiri"}', '{Astir}', false, 4),
 ('al.tirana.tirana.kombinat',       'neighborhood','{"sq":"Kombinat","en":"Kombinat"}', '{Kombinati}', false, 5),
 ('al.tirana.tirana.selite',         'neighborhood','{"sq":"Selitë","en":"Selita"}', '{Selite,Selita}', false, 6),
 ('al.tirana.tirana.don_bosko',      'neighborhood','{"sq":"Don Bosko","en":"Don Bosko"}', '{"Don Bosco"}', false, 7),
 ('al.tirana.tirana.21_dhjetori',    'neighborhood','{"sq":"21 Dhjetori","en":"21 Dhjetori"}', '{"21 Dhjetor"}', false, 8),
 ('al.tirana.tirana.liqeni_thate',   'neighborhood','{"sq":"Liqeni i Thatë","en":"Liqeni i Thate"}', '{"Liqeni i Thate","Dry Lake"}', false, 9),
 ('al.durres',                       'region',      '{"sq":"Qarku Durrës","en":"Durrës County"}', '{}', false, 2),
 ('al.durres.durres',                'city',        '{"sq":"Durrës","en":"Durrës","it":"Durazzo","ar":"دوريس"}', '{Durres,Durazzo}', true, 2),
 ('al.durres.durres.plazh',          'neighborhood','{"sq":"Plazh","en":"Plazh"}', '{Plazhi,"Durres Beach"}', true, 1),
 ('al.durres.durres.currila',        'neighborhood','{"sq":"Currila","en":"Currila"}', '{Curila}', false, 2),
 ('al.durres.durres.shkozet',        'neighborhood','{"sq":"Shkozet","en":"Shkozet"}', '{}', false, 3),
 ('al.vlore',                        'region',      '{"sq":"Qarku Vlorë","en":"Vlorë County"}', '{}', false, 3),
 ('al.vlore.vlore',                  'city',        '{"sq":"Vlorë","en":"Vlorë","it":"Valona","ar":"فلورا"}', '{Vlore,Vlora,Valona}', true, 3),
 ('al.vlore.vlore.lungomare',        'neighborhood','{"sq":"Lungomare","en":"Lungomare"}', '{}', true, 1),
 ('al.vlore.vlore.uji_ftohte',       'neighborhood','{"sq":"Uji i Ftohtë","en":"Uji i Ftohte"}', '{"Uji i Ftohte"}', false, 2),
 ('al.vlore.sarande',                'city',        '{"sq":"Sarandë","en":"Sarandë","it":"Saranda","ar":"ساراندا"}', '{Sarande,Saranda}', true, 4),
 ('al.vlore.himare',                 'city',        '{"sq":"Himarë","en":"Himarë"}', '{Himare,Himara}', true, 5),
 ('al.shkoder',                      'region',      '{"sq":"Qarku Shkodër","en":"Shkodër County"}', '{}', false, 4),
 ('al.shkoder.shkoder',              'city',        '{"sq":"Shkodër","en":"Shkodër","it":"Scutari"}', '{Shkoder,Shkodra,Scutari}', false, 6),
 ('al.elbasan',                      'region',      '{"sq":"Qarku Elbasan","en":"Elbasan County"}', '{}', false, 5),
 ('al.elbasan.elbasan',              'city',        '{"sq":"Elbasan","en":"Elbasan"}', '{}', false, 7),
 ('al.korce',                        'region',      '{"sq":"Qarku Korçë","en":"Korçë County"}', '{}', false, 6),
 ('al.korce.korce',                  'city',        '{"sq":"Korçë","en":"Korçë"}', '{Korce,Korca}', false, 8);

DO $$
DECLARE d int;
BEGIN
  FOR d IN 2..4 LOOP
    INSERT INTO geo.locations (country_code, parent_id, level, slug, path, name_i18n, aliases, is_popular, sort_order)
    SELECT 'AL',
           (SELECT p.id FROM geo.locations p WHERE p.country_code = 'AL' AND p.path = subpath(l.path::ltree, 0, d - 1)),
           l.level, subpath(l.path::ltree, d - 1, 1)::text, l.path::ltree, l.name, l.aliases, l.popular, l.sort
      FROM _loc l WHERE nlevel(l.path::ltree) = d;
  END LOOP;
END $$;

-- -----------------------------------------------------------------------------
-- Ledger chart of accounts
-- -----------------------------------------------------------------------------
INSERT INTO payment.ledger_accounts (code, name, kind) VALUES
 ('asset:paysera',               'Cash held at Paysera',              'asset'),
 ('asset:2checkout',             'Cash held at 2Checkout',            'asset'),
 ('asset:receivable',            'Accounts receivable',               'asset'),
 ('liability:deposits_held',     'Reservation / booking deposits held','liability'),
 ('liability:host_payouts',      'Payouts owed to hosts and sellers', 'liability'),
 ('tax:vat_payable',             'VAT payable',                       'liability'),
 ('revenue:promotions',          'Revenue — listing promotions',      'revenue'),
 ('revenue:subscriptions',       'Revenue — subscriptions',           'revenue'),
 ('revenue:commissions',         'Revenue — commissions',             'revenue'),
 ('revenue:booking_fees',        'Revenue — booking service fees',    'revenue'),
 ('expense:payment_fees',        'Payment provider fees',             'expense'),
 ('expense:ai_openqcore',        'AI inference (OpenQCore)',          'expense'),
 ('expense:refunds',             'Refunds and goodwill',              'expense'),
 ('equity:retained',             'Retained earnings',                 'equity');

-- -----------------------------------------------------------------------------
-- Staff roles, settings, flags
-- -----------------------------------------------------------------------------
INSERT INTO admin.staff_roles (key, name, permissions) VALUES
 ('owner',     'Owner',      '{*}'),
 ('admin',     'Administrator','{catalog.write,geo.write,i18n.write,trust.review,trust.act,users.manage,ads.review,settings.write,finance.read}'),
 ('moderator', 'Moderator',  '{trust.review,trust.act,listings.moderate,reviews.moderate}'),
 ('support',   'Support',    '{users.read,listings.read,messages.read_reported,deals.read}'),
 ('finance',   'Finance',    '{finance.read,finance.refund,payments.read}'),
 ('content',   'Content',    '{i18n.write,homepage.write,catalog.write}');

INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.default_expiry_days',      '60',  'Days until an active listing expires unless renewed'),
 ('listing.require_review_first_n',   '2',   'New accounts: first N listings go to pending_review'),
 ('listing.max_images',               '30',  'Maximum images per listing'),
 ('trust.auto_hold_threshold',        '70',  'Risk score at or above which a listing is held for review'),
 ('negotiation.default_max_rounds',   '12',  'Default max rounds for a negotiation'),
 ('booking.hold_minutes',             '15',  'How long a short-stay hold blocks the calendar awaiting payment'),
 ('messaging.max_message_chars',      '4000','Maximum characters in one message'),
 ('auth.otp_ttl_seconds',             '300', 'OTP lifetime'),
 ('auth.otp_max_attempts',            '5',   'Wrong OTP guesses before the challenge is burned');

INSERT INTO admin.feature_flags (key, enabled, rules) VALUES
 ('agent_negotiation',   false, '{"countries":["AL"],"percent":0}'),
 ('short_term_booking',  true,  '{"countries":["AL"]}'),
 ('ai_listing_draft',    true,  '{}'),
 ('ai_search_parse',     true,  '{}'),
 ('message_auto_translate', true, '{}'),
 ('reservations',        false, '{}');

INSERT INTO ads.packages (key, level, name_i18n, duration_hours, benefits) VALUES
 ('boost_7d',      1, '{"en":"Boost","sq":"Rritje"}',          168, '{priority_rank}'),
 ('featured_30d',  2, '{"en":"Featured","sq":"I veçuar"}',     720, '{priority_rank,badge}'),
 ('premium_7d',    3, '{"en":"Premium","sq":"Premium"}',       168, '{priority_rank,badge,highlight}'),
 ('elite_14d',     4, '{"en":"Elite","sq":"Elitë"}',           336, '{priority_rank,badge,highlight,homepage_eligible}'),
 ('spotlight_24h', 5, '{"en":"Spotlight","sq":"Në qendër"}',    24, '{priority_rank,badge,highlight,homepage_eligible}');

INSERT INTO reputation.dimensions (role, key, label_i18n, sort_order) VALUES
 ('seller','communication','{"en":"Communication","sq":"Komunikimi","ar":"التواصل"}',1),
 ('seller','accuracy','{"en":"Listing accuracy","sq":"Saktësia","ar":"دقة الإعلان"}',2),
 ('seller','honesty','{"en":"Honesty","sq":"Ndershmëria","ar":"الأمانة"}',3),
 ('buyer','communication','{"en":"Communication","sq":"Komunikimi","ar":"التواصل"}',1),
 ('buyer','reliability','{"en":"Reliability","sq":"Besueshmëria","ar":"الموثوقية"}',2),
 ('broker','communication','{"en":"Communication","sq":"Komunikimi","ar":"التواصل"}',1),
 ('broker','knowledge','{"en":"Market knowledge","sq":"Njohja e tregut","ar":"معرفة السوق"}',2),
 ('broker','honesty','{"en":"Honesty","sq":"Ndershmëria","ar":"الأمانة"}',3),
 ('host','cleanliness','{"en":"Cleanliness","sq":"Pastërtia","ar":"النظافة"}',1),
 ('host','accuracy','{"en":"Accuracy","sq":"Saktësia","ar":"الدقة"}',2),
 ('host','communication','{"en":"Communication","sq":"Komunikimi","ar":"التواصل"}',3),
 ('guest','respect','{"en":"Respect for the home","sq":"Respekti për shtëpinë","ar":"احترام المكان"}',1),
 ('guest','communication','{"en":"Communication","sq":"Komunikimi","ar":"التواصل"}',2);
