-- Marketing for businesses: paid banner campaigns per placement and duration, banner design and social
-- media packages done by VENDII's team, and one conversation per order between the business and the
-- marketing desk. A paid banner with its own artwork goes live by itself; with "design it for me" the
-- team delivers it within 48 hours. Banners in one slot rotate.

-- ---------------------------------------------------------------------------------------------------
-- Placements: a name buyers understand, and room for several campaigns in rotation
-- ---------------------------------------------------------------------------------------------------
ALTER TABLE ads.placements ADD COLUMN IF NOT EXISTS name_i18n jsonb NOT NULL DEFAULT '{}'::jsonb;
ALTER TABLE ads.placements ADD COLUMN IF NOT EXISTS sold boolean NOT NULL DEFAULT false;  -- offered to advertisers

UPDATE ads.placements SET max_items = 5 WHERE format IN ('banner_wide', 'banner_square');

UPDATE ads.placements SET sold = true, name_i18n = v.n::jsonb FROM (VALUES
  ('home.after_homes',      '{"en":"Homepage, under homes","sq":"Faqja kryesore, poshtë pronave","it":"Homepage, sotto gli immobili","ar":"الصفحة الرئيسية، تحت العقارات"}'),
  ('home.after_vehicles',   '{"en":"Homepage, under vehicles","sq":"Faqja kryesore, poshtë automjeteve","it":"Homepage, sotto i veicoli","ar":"الصفحة الرئيسية، تحت المركبات"}'),
  ('search.top',            '{"en":"Top of search results","sq":"Në krye të rezultateve","it":"In cima ai risultati","ar":"أعلى نتائج البحث"}'),
  ('search.inline',         '{"en":"Inside search results","sq":"Brenda rezultateve","it":"Tra i risultati","ar":"داخل نتائج البحث"}'),
  ('listing.sidebar',       '{"en":"Listing page, side","sq":"Faqja e njoftimit, anash","it":"Pagina annuncio, laterale","ar":"صفحة الإعلان، جانبي"}'),
  ('listing.below_details', '{"en":"Listing page, under the details","sq":"Faqja e njoftimit, poshtë detajeve","it":"Pagina annuncio, sotto i dettagli","ar":"صفحة الإعلان، تحت التفاصيل"}')
) AS v(k, n) WHERE ads.placements.key = v.k;

-- ---------------------------------------------------------------------------------------------------
-- Banners: native (text on colour) or creative (the advertiser's own artwork, desktop + mobile)
-- ---------------------------------------------------------------------------------------------------
ALTER TABLE ads.house_banners
  ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'native' CHECK (kind IN ('native', 'creative')),
  ADD COLUMN IF NOT EXISTS image_mobile_url text CHECK (image_mobile_url IS NULL OR image_mobile_url ~ '^(https://|/)'),
  ADD COLUMN IF NOT EXISTS alt_text text;
ALTER TABLE ads.house_banners ALTER COLUMN title_i18n SET DEFAULT '{}'::jsonb;

-- ---------------------------------------------------------------------------------------------------
-- What can be bought
-- ---------------------------------------------------------------------------------------------------
CREATE TABLE ads.banner_plans (
  key            text PRIMARY KEY,
  placement_key  text NOT NULL REFERENCES ads.placements(key) ON UPDATE CASCADE,
  days           smallint NOT NULL CHECK (days BETWEEN 1 AND 365),
  price_amount   bigint NOT NULL CHECK (price_amount >= 0),
  currency       char(3) NOT NULL DEFAULT 'EUR' REFERENCES geo.currencies(code),
  max_live       smallint NOT NULL DEFAULT 5 CHECK (max_live BETWEEN 1 AND 20),  -- campaigns rotating in the slot at once
  is_active      boolean NOT NULL DEFAULT true,
  sort           smallint NOT NULL DEFAULT 0,
  UNIQUE (placement_key, days)
);

CREATE TABLE ads.marketing_services (
  key              text PRIMARY KEY,
  kind             text NOT NULL CHECK (kind IN ('design', 'social')),
  name_i18n        jsonb NOT NULL,
  description_i18n jsonb NOT NULL DEFAULT '{}'::jsonb,
  includes_i18n    jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"en": ["…", "…"]}
  channels         text[] NOT NULL DEFAULT '{}',         -- facebook, instagram, tiktok
  price_amount     bigint NOT NULL CHECK (price_amount >= 0),
  currency         char(3) NOT NULL DEFAULT 'EUR' REFERENCES geo.currencies(code),
  delivery_hours   smallint NOT NULL DEFAULT 48 CHECK (delivery_hours BETWEEN 1 AND 2160),
  is_active        boolean NOT NULL DEFAULT true,
  sort             smallint NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------------------------------------------
-- Orders and the conversation with the marketing desk
-- ---------------------------------------------------------------------------------------------------
CREATE TABLE ads.marketing_orders (
  id               uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  public_code      text NOT NULL UNIQUE DEFAULT ('MK-' || upper(substr(md5(random()::text), 1, 8))),
  account_id       uuid NOT NULL REFERENCES identity.accounts(id),
  user_id          uuid REFERENCES identity.users(id),
  kind             text NOT NULL CHECK (kind IN ('banner', 'service', 'inquiry')),
  plan_key         text REFERENCES ads.banner_plans(key) ON UPDATE CASCADE,
  placement_key    text REFERENCES ads.placements(key) ON UPDATE CASCADE,
  service_key      text REFERENCES ads.marketing_services(key) ON UPDATE CASCADE,
  with_design      boolean NOT NULL DEFAULT false,
  listing_id       uuid REFERENCES listing.listings(id),
  starts_at        timestamptz,
  ends_at          timestamptz,
  link_url         text CHECK (link_url IS NULL OR link_url ~ '^(https://|/)'),
  headline         text CHECK (headline IS NULL OR length(headline) <= 120),
  brief            text CHECK (brief IS NULL OR length(brief) <= 4000),
  desktop_asset_id uuid REFERENCES media.assets(id),
  mobile_asset_id  uuid REFERENCES media.assets(id),
  currency         char(3) NOT NULL DEFAULT 'EUR' REFERENCES geo.currencies(code),
  total            bigint NOT NULL DEFAULT 0 CHECK (total >= 0),
  status           text NOT NULL DEFAULT 'pending_payment' CHECK (status IN
                     ('open', 'pending_payment', 'in_design', 'scheduled', 'live', 'in_progress', 'delivered', 'ended', 'cancelled')),
  payment_id       uuid REFERENCES payment.payments(id),
  banner_id        uuid REFERENCES ads.house_banners(id),
  paid_at          timestamptz,
  due_at           timestamptz,
  delivered_at     timestamptz,
  deliverable_url  text CHECK (deliverable_url IS NULL OR deliverable_url ~ '^https://'),
  last_message_at  timestamptz,
  staff_unread     integer NOT NULL DEFAULT 0,
  customer_unread  integer NOT NULL DEFAULT 0,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now(),
  CHECK (kind <> 'banner' OR (plan_key IS NOT NULL AND placement_key IS NOT NULL)),
  CHECK (kind <> 'service' OR service_key IS NOT NULL)
);
CREATE INDEX ix_mk_orders_account ON ads.marketing_orders (account_id, created_at DESC);
CREATE INDEX ix_mk_orders_desk ON ads.marketing_orders (status, due_at) WHERE status IN ('open', 'in_design', 'in_progress');
SELECT core.add_touch_trigger('ads.marketing_orders');

CREATE TABLE ads.marketing_messages (
  id          uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  order_id    uuid NOT NULL REFERENCES ads.marketing_orders(id) ON DELETE CASCADE,
  author      text NOT NULL CHECK (author IN ('customer', 'staff', 'system')),
  user_id     uuid REFERENCES identity.users(id),
  body        text NOT NULL CHECK (length(body) BETWEEN 1 AND 4000),
  asset_id    uuid REFERENCES media.assets(id),
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_mk_messages_order ON ads.marketing_messages (order_id, created_at);

-- ---------------------------------------------------------------------------------------------------
-- Prices (EUR, editable in Dashboard → Ads). Homepage slots cost most, inline and detail slots least.
-- ---------------------------------------------------------------------------------------------------
INSERT INTO ads.banner_plans (key, placement_key, days, price_amount, sort) VALUES
  ('home.after_homes.7',       'home.after_homes',       7,   4900, 10),
  ('home.after_homes.14',      'home.after_homes',      14,   8900, 11),
  ('home.after_homes.30',      'home.after_homes',      30,  15900, 12),
  ('home.after_vehicles.7',    'home.after_vehicles',    7,   4900, 20),
  ('home.after_vehicles.14',   'home.after_vehicles',   14,   8900, 21),
  ('home.after_vehicles.30',   'home.after_vehicles',   30,  15900, 22),
  ('search.top.7',             'search.top',             7,   3900, 30),
  ('search.top.14',            'search.top',            14,   6900, 31),
  ('search.top.30',            'search.top',            30,  11900, 32),
  ('search.inline.7',          'search.inline',          7,   2900, 40),
  ('search.inline.14',         'search.inline',         14,   4900, 41),
  ('search.inline.30',         'search.inline',         30,   8900, 42),
  ('listing.sidebar.7',        'listing.sidebar',        7,   2900, 50),
  ('listing.sidebar.14',       'listing.sidebar',       14,   4900, 51),
  ('listing.sidebar.30',       'listing.sidebar',       30,   8900, 52),
  ('listing.below_details.7',  'listing.below_details',  7,   2500, 60),
  ('listing.below_details.14', 'listing.below_details', 14,   4500, 61),
  ('listing.below_details.30', 'listing.below_details', 30,   7900, 62)
ON CONFLICT (key) DO NOTHING;

INSERT INTO ads.marketing_services (key, kind, name_i18n, description_i18n, includes_i18n, channels, price_amount, delivery_hours, sort) VALUES
  ('banner_design', 'design',
   '{"en":"Banner designed for you","sq":"Baner i dizajnuar për ju","it":"Banner progettato per te","ar":"تصميم البانر لك"}',
   '{"en":"Our designers make the banner in every size the slot needs, with professional images and copy.","sq":"Dizajnerët tanë e bëjnë banerin në çdo madhësi, me imazhe dhe tekste profesionale.","it":"I nostri designer creano il banner in ogni formato, con immagini e testi professionali.","ar":"يصمم فريقنا البانر بكل المقاسات المطلوبة، بصور ونصوص دعائية احترافية."}',
   '{"en":["Desktop and mobile sizes","Professional images and promotional copy","2 rounds of changes","Ready within 48 hours"],"sq":["Madhësi për desktop dhe celular","Imazhe dhe tekste promovuese profesionale","2 raunde ndryshimesh","Gati brenda 48 orëve"],"it":["Formati desktop e mobile","Immagini e testi promozionali professionali","2 giri di modifiche","Pronto entro 48 ore"],"ar":["مقاسات الكمبيوتر والموبايل","صور ونصوص دعائية احترافية","جولتان من التعديلات","جاهز خلال 48 ساعة"]}',
   '{}', 3900, 48, 10),
  ('social_one', 'social',
   '{"en":"Social: one platform","sq":"Rrjete sociale: një platformë","it":"Social: una piattaforma","ar":"سوشيال: منصة واحدة"}',
   '{"en":"Your listing or brand on VENDII''s Facebook or Instagram.","sq":"Njoftimi ose marka juaj në Facebook ose Instagram të VENDII.","it":"Il tuo annuncio o marchio sulla pagina Facebook o Instagram di VENDII.","ar":"إعلانك أو علامتك على فيسبوك أو إنستجرام VENDII."}',
   '{"en":["1 designed post + 1 story","Facebook or Instagram","Professional copy","Published within 48 hours"],"sq":["1 postim + 1 story","Facebook ose Instagram","Tekst profesional","Publikuar brenda 48 orëve"],"it":["1 post + 1 storia","Facebook o Instagram","Testi professionali","Pubblicato entro 48 ore"],"ar":["منشور مصمم + ستوري","فيسبوك أو إنستجرام","نص دعائي احترافي","النشر خلال 48 ساعة"]}',
   '{facebook,instagram}', 2900, 48, 20),
  ('social_duo', 'social',
   '{"en":"Social: Facebook + Instagram","sq":"Rrjete sociale: Facebook + Instagram","it":"Social: Facebook + Instagram","ar":"سوشيال: فيسبوك + إنستجرام"}',
   '{"en":"The same campaign on both, designed to fit each feed.","sq":"E njëjta fushatë në të dyja, e përshtatur për secilën.","it":"La stessa campagna su entrambi, adattata a ogni feed.","ar":"الحملة نفسها على المنصتين، مصممة لكل منصة."}',
   '{"en":["2 designed posts + 2 stories","Facebook and Instagram","A short reel from your photos","Published within 48 hours"],"sq":["2 postime + 2 story","Facebook dhe Instagram","Një reel i shkurtër nga fotot tuaja","Publikuar brenda 48 orëve"],"it":["2 post + 2 storie","Facebook e Instagram","Un breve reel dalle tue foto","Pubblicato entro 48 ore"],"ar":["منشوران مصممان + ستوريان","فيسبوك وإنستجرام","ريل قصير من صورك","النشر خلال 48 ساعة"]}',
   '{facebook,instagram}', 5900, 48, 30),
  ('social_trio', 'social',
   '{"en":"Social: Facebook + Instagram + TikTok","sq":"Rrjete sociale: Facebook + Instagram + TikTok","it":"Social: Facebook + Instagram + TikTok","ar":"سوشيال: فيسبوك + إنستجرام + تيك توك"}',
   '{"en":"Full reach with a short video made for TikTok and Reels.","sq":"Shtrirje e plotë me një video të shkurtër për TikTok dhe Reels.","it":"Massima copertura con un breve video per TikTok e Reels.","ar":"أوسع انتشار مع فيديو قصير مصمم لتيك توك والريلز."}',
   '{"en":["3 designed posts + 3 stories","A 15–30 s video for TikTok and Reels","Facebook, Instagram and TikTok","Published within 72 hours"],"sq":["3 postime + 3 story","Video 15–30 s për TikTok dhe Reels","Facebook, Instagram dhe TikTok","Publikuar brenda 72 orëve"],"it":["3 post + 3 storie","Video da 15–30 s per TikTok e Reels","Facebook, Instagram e TikTok","Pubblicato entro 72 ore"],"ar":["3 منشورات + 3 ستوري","فيديو 15–30 ثانية لتيك توك والريلز","فيسبوك وإنستجرام وتيك توك","النشر خلال 72 ساعة"]}',
   '{facebook,instagram,tiktok}', 11900, 72, 40),
  ('social_month', 'social',
   '{"en":"Social: a month of campaigns","sq":"Rrjete sociale: një muaj fushatash","it":"Social: un mese di campagne","ar":"سوشيال: شهر كامل من الحملات"}',
   '{"en":"A planned month on all three platforms with a monthly report.","sq":"Një muaj i planifikuar në tri platformat me raport mujor.","it":"Un mese pianificato sulle tre piattaforme con report mensile.","ar":"شهر مخطط على المنصات الثلاث مع تقرير شهري."}',
   '{"en":["12 posts, 12 stories, 4 videos","Facebook, Instagram and TikTok","Content calendar agreed with you","Monthly results report"],"sq":["12 postime, 12 story, 4 video","Facebook, Instagram dhe TikTok","Kalendar përmbajtjeje me ju","Raport mujor rezultatesh"],"it":["12 post, 12 storie, 4 video","Facebook, Instagram e TikTok","Calendario contenuti concordato","Report mensile dei risultati"],"ar":["12 منشور، 12 ستوري، 4 فيديوهات","فيسبوك وإنستجرام وتيك توك","خطة محتوى نتفق عليها معك","تقرير نتائج شهري"]}',
   '{facebook,instagram,tiktok}', 34900, 720, 50)
ON CONFLICT (key) DO NOTHING;

INSERT INTO admin.settings (key, value, description) VALUES
 ('marketing.desk_email', '""', 'Where new marketing orders and messages are emailed (empty = dashboard only)'),
 ('marketing.design_hours', '48', 'Hours the team has to deliver a banner designed for the customer')
ON CONFLICT (key) DO NOTHING;

-- A role for the people who run the marketing desk.
INSERT INTO admin.staff_roles (key, name, permissions) VALUES
  ('marketing', 'Marketing', '{ads.write,listings.read,users.read,homepage.read}')
ON CONFLICT (key) DO NOTHING;
