-- =============================================================================
-- VENDII — 0014 Jobs, a third sector next to Real Estate and Vehicles
--  * Anyone can post a job (a person hiring at home, a shop, a company); businesses post under their name.
--  * A job is a listing in the `jobs` sector with transaction type `job`; the price is the salary and its
--    period (hour / month / year) is chosen by the poster. Candidates apply through VENDII Messenger
--    (their CV travels as an attachment), so the whole hiring conversation stays in one place.
--  * Categories, fields and filters are data, edited from the Owner Dashboard like the other sectors.
-- =============================================================================

INSERT INTO catalog.sectors (key, name_i18n, is_active, launched_countries, capabilities, sort_order) VALUES
  ('jobs', '{"en":"Jobs","sq":"Punë","ar":"وظائف","it":"Lavoro"}', true, '{AL}', '{appointments}', 3)
ON CONFLICT (key) DO UPDATE SET is_active = true, launched_countries = EXCLUDED.launched_countries;

INSERT INTO catalog.transaction_types (key, name_i18n, price_period, sort_order) VALUES
  ('job', '{"en":"Job offer","sq":"Ofertë pune","ar":"عرض عمل","it":"Offerta di lavoro"}', 'month', 4)
ON CONFLICT (key) DO NOTHING;

INSERT INTO catalog.workflow_definitions (key, version, is_active, definition) VALUES
('job_application', 1, true, $${
  "initial": "applied",
  "terminal": ["hired", "rejected", "withdrawn"],
  "states": ["applied","shortlisted","interview","offer","hired","rejected","withdrawn"],
  "transitions": [
    {"from":"applied","to":"shortlisted","event":"shortlist","actor":["seller","broker"]},
    {"from":["applied","shortlisted"],"to":"interview","event":"invite_interview","actor":["seller","broker"]},
    {"from":["shortlisted","interview"],"to":"offer","event":"make_offer","actor":["seller","broker"]},
    {"from":"offer","to":"hired","event":"accept_offer","actor":["buyer"]},
    {"from":["applied","shortlisted","interview","offer"],"to":"rejected","event":"reject","actor":["seller","broker"]},
    {"from":["applied","shortlisted","interview","offer"],"to":"withdrawn","event":"withdraw","actor":["buyer"]}
  ]
}$$::jsonb)
ON CONFLICT (key, version) DO NOTHING;

-- Category tree ---------------------------------------------------------------------
CREATE TEMP TABLE _jcat (slug text, name jsonb, icon text, sort int) ON COMMIT DROP;
INSERT INTO _jcat VALUES
 ('it_software',        '{"en":"IT & software","sq":"IT & softuer","ar":"تقنية المعلومات والبرمجيات","it":"IT e software"}','code',1),
 ('sales_marketing',    '{"en":"Sales & marketing","sq":"Shitje & marketing","ar":"المبيعات والتسويق","it":"Vendite e marketing"}','megaphone',2),
 ('hospitality_tourism','{"en":"Hospitality & tourism","sq":"Hoteleri & turizëm","ar":"الضيافة والسياحة","it":"Ristorazione e turismo"}','utensils',3),
 ('construction',       '{"en":"Construction & trades","sq":"Ndërtim & zanate","ar":"البناء والحِرف","it":"Edilizia e mestieri"}','hard-hat',4),
 ('healthcare',         '{"en":"Healthcare","sq":"Shëndetësi","ar":"الرعاية الصحية","it":"Sanità"}','stethoscope',5),
 ('education',          '{"en":"Education & training","sq":"Arsim & trajnim","ar":"التعليم والتدريب","it":"Istruzione e formazione"}','graduation-cap',6),
 ('finance_accounting', '{"en":"Finance & accounting","sq":"Financë & kontabilitet","ar":"المالية والمحاسبة","it":"Finanza e contabilità"}','calculator',7),
 ('administration',     '{"en":"Office & administration","sq":"Zyrë & administratë","ar":"الإدارة والأعمال المكتبية","it":"Ufficio e amministrazione"}','folder',8),
 ('customer_service',   '{"en":"Customer service & call centre","sq":"Shërbim klienti & call center","ar":"خدمة العملاء ومراكز الاتصال","it":"Assistenza clienti e call center"}','headset',9),
 ('logistics_transport','{"en":"Logistics & drivers","sq":"Logjistikë & shoferë","ar":"اللوجستيات والسائقون","it":"Logistica e autisti"}','truck',10),
 ('retail',             '{"en":"Retail & shops","sq":"Shitje me pakicë","ar":"البيع بالتجزئة","it":"Commercio al dettaglio"}','shopping-bag',11),
 ('manufacturing',      '{"en":"Manufacturing & production","sq":"Prodhim","ar":"التصنيع والإنتاج","it":"Produzione"}','factory',12),
 ('engineering',        '{"en":"Engineering & architecture","sq":"Inxhinieri & arkitekturë","ar":"الهندسة والعمارة","it":"Ingegneria e architettura"}','drafting-compass',13),
 ('legal',              '{"en":"Legal","sq":"Ligjore","ar":"القانون","it":"Legale"}','scale',14),
 ('real_estate_jobs',   '{"en":"Real estate & property","sq":"Imobiliare","ar":"العقارات","it":"Immobiliare"}','building',15),
 ('beauty_wellness',    '{"en":"Beauty & wellness","sq":"Bukuri & mirëqenie","ar":"التجميل والعناية","it":"Bellezza e benessere"}','sparkles',16),
 ('household',          '{"en":"Household & care","sq":"Shtëpiake & kujdes","ar":"الأعمال المنزلية والرعاية","it":"Lavori domestici e assistenza"}','home',17),
 ('other_jobs',         '{"en":"Other jobs","sq":"Punë të tjera","ar":"وظائف أخرى","it":"Altri lavori"}','briefcase',99);

INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
VALUES ('jobs', NULL, 'jobs', 'jobs', 1, '{"en":"Jobs","sq":"Punë","ar":"وظائف","it":"Lavoro"}', 'briefcase', false, 3)
ON CONFLICT (path) DO NOTHING;

INSERT INTO catalog.categories (sector_key, parent_id, slug, path, depth, name_i18n, icon, is_leaf, sort_order)
SELECT 'jobs', p.id, j.slug, ('jobs.' || j.slug)::ltree, 2, j.name, j.icon, true, j.sort
  FROM _jcat j, catalog.categories p WHERE p.path = 'jobs'
ON CONFLICT (path) DO NOTHING;

-- Fields ------------------------------------------------------------------------------
INSERT INTO catalog.attribute_definitions (key, data_type, unit_kind, canonical_unit, label_i18n, validation, options_source, is_pii) VALUES
 ('employment_type',  'enum',      NULL,NULL,'{"en":"Employment type","sq":"Lloji i punësimit","ar":"نوع التوظيف","it":"Tipo di contratto"}','{}','attribute_options',false),
 ('work_mode',        'enum',      NULL,NULL,'{"en":"Where you work","sq":"Ku punohet","ar":"مكان العمل","it":"Modalità"}','{}','attribute_options',false),
 ('experience_level', 'enum',      NULL,NULL,'{"en":"Experience level","sq":"Niveli i përvojës","ar":"مستوى الخبرة","it":"Livello di esperienza"}','{}','attribute_options',false),
 ('experience_years', 'integer',   NULL,NULL,'{"en":"Years of experience","sq":"Vite përvojë","ar":"سنوات الخبرة","it":"Anni di esperienza"}','{"min":0,"max":50}',NULL,false),
 ('education_level',  'enum',      NULL,NULL,'{"en":"Education","sq":"Arsimimi","ar":"المؤهل العلمي","it":"Titolo di studio"}','{}','attribute_options',false),
 ('job_languages',    'multi_enum',NULL,NULL,'{"en":"Languages","sq":"Gjuhët","ar":"اللغات","it":"Lingue"}','{}','attribute_options',false),
 ('work_authorization','enum',     NULL,NULL,'{"en":"Who can apply","sq":"Kush mund të aplikojë","ar":"من يحق له التقديم","it":"Chi può candidarsi"}','{}','attribute_options',false),
 ('benefits',         'multi_enum',NULL,NULL,'{"en":"Benefits","sq":"Përfitimet","ar":"المزايا","it":"Benefit"}','{}','attribute_options',false),
 ('shift',            'enum',      NULL,NULL,'{"en":"Working hours","sq":"Orari","ar":"ساعات العمل","it":"Orario"}','{}','attribute_options',false),
 ('openings',         'integer',   NULL,NULL,'{"en":"Open positions","sq":"Vende të lira","ar":"عدد الشواغر","it":"Posizioni aperte"}','{"min":1,"max":500}',NULL,false),
 ('start_date',       'date',      NULL,NULL,'{"en":"Start date","sq":"Data e fillimit","ar":"تاريخ البدء","it":"Data di inizio"}','{}',NULL,false),
 ('company_size',     'enum',      NULL,NULL,'{"en":"Company size","sq":"Madhësia e kompanisë","ar":"حجم الشركة","it":"Dimensione azienda"}','{}','attribute_options',false)
ON CONFLICT (key) DO NOTHING;

CREATE TEMP TABLE _jopt (attr text, val text, label jsonb, sort int) ON COMMIT DROP;
INSERT INTO _jopt VALUES
 ('employment_type','full_time','{"en":"Full-time","sq":"Me kohë të plotë","ar":"دوام كامل","it":"Tempo pieno"}',1),
 ('employment_type','part_time','{"en":"Part-time","sq":"Me kohë të pjesshme","ar":"دوام جزئي","it":"Part-time"}',2),
 ('employment_type','contract','{"en":"Fixed-term contract","sq":"Kontratë me afat","ar":"عقد محدد المدة","it":"Tempo determinato"}',3),
 ('employment_type','freelance','{"en":"Freelance","sq":"Freelance","ar":"عمل حر","it":"Freelance"}',4),
 ('employment_type','internship','{"en":"Internship","sq":"Praktikë","ar":"تدريب","it":"Tirocinio"}',5),
 ('employment_type','seasonal','{"en":"Seasonal","sq":"Sezonale","ar":"موسمي","it":"Stagionale"}',6),
 ('work_mode','on_site','{"en":"On site","sq":"Në vend","ar":"في مقر العمل","it":"In sede"}',1),
 ('work_mode','hybrid','{"en":"Hybrid","sq":"Hibride","ar":"هجين","it":"Ibrido"}',2),
 ('work_mode','remote','{"en":"Remote","sq":"Në distancë","ar":"عن بُعد","it":"Da remoto"}',3),
 ('experience_level','no_experience','{"en":"No experience needed","sq":"Pa përvojë","ar":"بدون خبرة","it":"Nessuna esperienza"}',1),
 ('experience_level','junior','{"en":"Junior","sq":"Junior","ar":"مبتدئ","it":"Junior"}',2),
 ('experience_level','mid','{"en":"Mid-level","sq":"Mesatar","ar":"متوسط","it":"Intermedio"}',3),
 ('experience_level','senior','{"en":"Senior","sq":"Senior","ar":"خبير","it":"Senior"}',4),
 ('experience_level','lead','{"en":"Lead / manager","sq":"Drejtues / menaxher","ar":"قيادي / مدير","it":"Responsabile / manager"}',5),
 ('education_level','none','{"en":"Not required","sq":"Nuk kërkohet","ar":"غير مطلوب","it":"Non richiesto"}',1),
 ('education_level','high_school','{"en":"High school","sq":"Shkollë e mesme","ar":"ثانوية عامة","it":"Diploma"}',2),
 ('education_level','vocational','{"en":"Vocational","sq":"Profesionale","ar":"تعليم مهني","it":"Formazione professionale"}',3),
 ('education_level','bachelor','{"en":"Bachelor''s","sq":"Bachelor","ar":"بكالوريوس","it":"Laurea triennale"}',4),
 ('education_level','master','{"en":"Master''s","sq":"Master","ar":"ماجستير","it":"Laurea magistrale"}',5),
 ('education_level','doctorate','{"en":"Doctorate","sq":"Doktoraturë","ar":"دكتوراه","it":"Dottorato"}',6),
 ('job_languages','sq','{"en":"Albanian","sq":"Shqip","ar":"الألبانية","it":"Albanese"}',1),
 ('job_languages','en','{"en":"English","sq":"Anglisht","ar":"الإنجليزية","it":"Inglese"}',2),
 ('job_languages','it','{"en":"Italian","sq":"Italisht","ar":"الإيطالية","it":"Italiano"}',3),
 ('job_languages','de','{"en":"German","sq":"Gjermanisht","ar":"الألمانية","it":"Tedesco"}',4),
 ('job_languages','el','{"en":"Greek","sq":"Greqisht","ar":"اليونانية","it":"Greco"}',5),
 ('job_languages','fr','{"en":"French","sq":"Frëngjisht","ar":"الفرنسية","it":"Francese"}',6),
 ('job_languages','tr','{"en":"Turkish","sq":"Turqisht","ar":"التركية","it":"Turco"}',7),
 ('job_languages','ar','{"en":"Arabic","sq":"Arabisht","ar":"العربية","it":"Arabo"}',8),
 ('job_languages','es','{"en":"Spanish","sq":"Spanjisht","ar":"الإسبانية","it":"Spagnolo"}',9),
 ('work_authorization','anyone','{"en":"Anyone allowed to work here","sq":"Kushdo me të drejtë pune","ar":"كل من يحق له العمل هنا","it":"Chiunque possa lavorare qui"}',1),
 ('work_authorization','citizens_only','{"en":"Citizens and residents only","sq":"Vetëm shtetas dhe rezidentë","ar":"المواطنون والمقيمون فقط","it":"Solo cittadini e residenti"}',2),
 ('work_authorization','work_permit_support','{"en":"We help with the work permit","sq":"Ndihmojmë me lejen e punës","ar":"نساعد في تصريح العمل","it":"Aiutiamo con il permesso"}',3),
 ('work_authorization','visa_sponsorship','{"en":"Visa sponsorship available","sq":"Sponsorizim vize","ar":"كفالة تأشيرة متاحة","it":"Sponsorizzazione visto"}',4),
 ('benefits','health_insurance','{"en":"Health insurance","sq":"Sigurim shëndetësor","ar":"تأمين صحي","it":"Assicurazione sanitaria"}',1),
 ('benefits','meals','{"en":"Meals","sq":"Ushqim","ar":"وجبات","it":"Pasti"}',2),
 ('benefits','transport','{"en":"Transport","sq":"Transport","ar":"مواصلات","it":"Trasporto"}',3),
 ('benefits','accommodation','{"en":"Accommodation","sq":"Akomodim","ar":"سكن","it":"Alloggio"}',4),
 ('benefits','bonus','{"en":"Bonus","sq":"Bonus","ar":"مكافآت","it":"Bonus"}',5),
 ('benefits','training','{"en":"Training","sq":"Trajnim","ar":"تدريب","it":"Formazione"}',6),
 ('benefits','flexible_hours','{"en":"Flexible hours","sq":"Orar fleksibël","ar":"ساعات مرنة","it":"Orario flessibile"}',7),
 ('benefits','paid_leave','{"en":"Paid leave","sq":"Pushime të paguara","ar":"إجازات مدفوعة","it":"Ferie retribuite"}',8),
 ('shift','day','{"en":"Day","sq":"Ditë","ar":"نهاري","it":"Giorno"}',1),
 ('shift','evening','{"en":"Evening","sq":"Mbrëmje","ar":"مسائي","it":"Sera"}',2),
 ('shift','night','{"en":"Night","sq":"Natë","ar":"ليلي","it":"Notte"}',3),
 ('shift','rotating','{"en":"Rotating shifts","sq":"Turne","ar":"مناوبات","it":"Turni"}',4),
 ('shift','weekends','{"en":"Weekends","sq":"Fundjavë","ar":"عطلة نهاية الأسبوع","it":"Weekend"}',5),
 ('company_size','1_10','{"en":"1–10","sq":"1–10","ar":"1–10","it":"1–10"}',1),
 ('company_size','11_50','{"en":"11–50","sq":"11–50","ar":"11–50","it":"11–50"}',2),
 ('company_size','51_200','{"en":"51–200","sq":"51–200","ar":"51–200","it":"51–200"}',3),
 ('company_size','200_plus','{"en":"200+","sq":"200+","ar":"200+","it":"200+"}',4);

INSERT INTO catalog.attribute_options (attribute_id, value_key, label_i18n, sort_order)
SELECT a.id, o.val, o.label, o.sort FROM _jopt o JOIN catalog.attribute_definitions a ON a.key = o.attr
 WHERE NOT EXISTS (SELECT 1 FROM catalog.attribute_options x WHERE x.attribute_id = a.id AND x.value_key = o.val
                     AND x.parent_option_id IS NULL);

-- Category ↔ field wiring on the `jobs` root (inherited by every job category) -------------------
CREATE TEMP TABLE _jca (attr text, req bool, filt bool, widget text, srch bool, card bool, grp text, sort int) ON COMMIT DROP;
INSERT INTO _jca VALUES
 ('employment_type',   true, true, 'multi_select', true, true, 'basics',   1),
 ('work_mode',         true, true, 'multi_select', true, true, 'basics',   2),
 ('experience_level',  false,true, 'multi_select', false,true, 'basics',   3),
 ('experience_years',  false,true, 'range',        false,false,'details',  4),
 ('education_level',   false,true, 'multi_select', false,false,'details',  5),
 ('job_languages',     false,true, 'multi_select', true, false,'details',  6),
 ('shift',             false,true, 'multi_select', false,false,'details',  7),
 ('work_authorization',false,true, 'select',       false,false,'details',  8),
 ('benefits',          false,true, 'multi_select', true, false,'features', 9),
 ('openings',          false,false, NULL,          false,false,'details', 10),
 ('start_date',        false,false, NULL,          false,false,'details', 11),
 ('company_size',      false,true, 'select',       false,false,'details', 12);

INSERT INTO catalog.category_attributes
  (category_id, attribute_id, is_required, is_filterable, filter_widget, is_searchable, show_in_card, form_group, sort_order)
SELECT c.id, a.id, x.req, x.filt, x.widget, x.srch, x.card, x.grp, x.sort
  FROM _jca x, catalog.categories c, catalog.attribute_definitions a
 WHERE c.path = 'jobs' AND a.key = x.attr
ON CONFLICT (category_id, attribute_id) DO NOTHING;

INSERT INTO catalog.category_transaction_types (category_id, transaction_type, workflow_key)
SELECT c.id, 'job', 'job_application' FROM catalog.categories c WHERE c.path <@ 'jobs' AND c.is_leaf
ON CONFLICT (category_id, transaction_type) DO NOTHING;

-- Job posts stay up 30 days by default (renewable), like most job boards.
INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.expiry_days.jobs', '30', 'Days until an active job post expires unless renewed')
ON CONFLICT (key) DO NOTHING;
