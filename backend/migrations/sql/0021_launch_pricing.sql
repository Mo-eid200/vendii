-- VENDII Launch Pricing v1.
-- 1. Lower base prices for listing promotions (levels, flash deals, ribbons) and for business banners.
-- 2. Social media add-ons a seller can put on a listing (3 days to a month), produced by the marketing desk.
-- 3. Business social packages priced per duration (7 / 14 / 30 days); banner design 15 €.
-- 4. A launch discount (50 % for 6 months) per area, editable in the dashboard; never stacked with other
--    discounts unless the owner allows it.

-- ---------------------------------------------------------------------------------------------------
-- Social add-ons are a fourth kind of promotion option
-- ---------------------------------------------------------------------------------------------------
ALTER TABLE ads.products DROP CONSTRAINT IF EXISTS products_kind_check;
ALTER TABLE ads.products ADD CONSTRAINT products_kind_check CHECK (kind IN ('tier', 'ribbon', 'flash', 'social'));
ALTER TABLE ads.products ADD COLUMN IF NOT EXISTS channels text[] NOT NULL DEFAULT '{}';
ALTER TABLE ads.products ADD COLUMN IF NOT EXISTS includes_i18n jsonb NOT NULL DEFAULT '{}'::jsonb;

INSERT INTO ads.products (key, kind, level, name_i18n, description_i18n, ribbon_i18n, tone, benefits, allowed_durations,
                          sort_order, channels, includes_i18n) VALUES
  ('social_one', 'social', NULL,
   '{"en":"One platform","sq":"Një platformë","it":"Una piattaforma","ar":"منصة واحدة"}',
   '{"en":"Your listing on VENDII''s Facebook or Instagram.","sq":"Njoftimi juaj në Facebook ose Instagram të VENDII.","it":"Il tuo annuncio sul Facebook o Instagram di VENDII.","ar":"إعلانك على فيسبوك أو إنستجرام VENDII."}',
   '{}', 'ink', '{}', '{3d,7d,14d,30d}', 30, '{facebook,instagram}',
   '{"en":["Designed posts and stories through the period","Professional copy"],"sq":["Postime dhe story gjatë periudhës","Tekst profesional"],"it":["Post e storie per tutto il periodo","Testi professionali"],"ar":["منشورات وستوري طوال المدة","نص دعائي احترافي"]}'),
  ('social_duo', 'social', NULL,
   '{"en":"Facebook + Instagram","sq":"Facebook + Instagram","it":"Facebook + Instagram","ar":"فيسبوك + إنستجرام"}',
   '{"en":"Your listing on both, designed for each feed.","sq":"Njoftimi në të dyja, i përshtatur për secilën.","it":"Il tuo annuncio su entrambi, adattato a ogni feed.","ar":"إعلانك على المنصتين، بتصميم لكل منصة."}',
   '{}', 'ink', '{}', '{3d,7d,14d,30d}', 31, '{facebook,instagram}',
   '{"en":["Posts and stories on both platforms","Professional copy"],"sq":["Postime dhe story në të dyja","Tekst profesional"],"it":["Post e storie su entrambe","Testi professionali"],"ar":["منشورات وستوري على المنصتين","نص دعائي احترافي"]}'),
  ('social_tiktok', 'social', NULL,
   '{"en":"TikTok + 5 s AI video","sq":"TikTok + video AI 5 s","it":"TikTok + video AI 5 s","ar":"تيك توك + فيديو AI ٥ ثوانٍ"}',
   '{"en":"A 5-second video made from your photos, on TikTok and Reels.","sq":"Një video 5 sekondash nga fotot tuaja, në TikTok dhe Reels.","it":"Un video di 5 secondi dalle tue foto, su TikTok e Reels.","ar":"فيديو ٥ ثوانٍ من صورك على تيك توك والريلز."}',
   '{}', 'ink', '{}', '{3d,7d,14d,30d}', 32, '{tiktok}',
   '{"en":["5-second video from your photos","TikTok and Reels"],"sq":["Video 5 sekonda nga fotot","TikTok dhe Reels"],"it":["Video di 5 secondi dalle foto","TikTok e Reels"],"ar":["فيديو ٥ ثوانٍ من صورك","تيك توك والريلز"]}'),
  ('social_all', 'social', NULL,
   '{"en":"All platforms","sq":"Të gjitha platformat","it":"Tutte le piattaforme","ar":"كل المنصات"}',
   '{"en":"Facebook, Instagram and TikTok, with the 5-second AI video.","sq":"Facebook, Instagram dhe TikTok, me videon AI 5 sekonda.","it":"Facebook, Instagram e TikTok, con il video AI di 5 secondi.","ar":"فيسبوك وإنستجرام وتيك توك مع فيديو AI ٥ ثوانٍ."}',
   '{}', 'ink', '{}', '{3d,7d,14d,30d}', 33, '{facebook,instagram,tiktok}',
   '{"en":["Facebook, Instagram and TikTok","5-second AI video","Posts and stories through the period"],"sq":["Facebook, Instagram dhe TikTok","Video AI 5 sekonda","Postime dhe story gjatë periudhës"],"it":["Facebook, Instagram e TikTok","Video AI di 5 secondi","Post e storie per tutto il periodo"],"ar":["فيسبوك وإنستجرام وتيك توك","فيديو AI ٥ ثوانٍ","منشورات وستوري طوال المدة"]}')
ON CONFLICT (key) DO NOTHING;

-- ---------------------------------------------------------------------------------------------------
-- Listing promotion prices for Albania (EUR cents): product → duration → amount
-- ---------------------------------------------------------------------------------------------------
CREATE TEMP TABLE launch_prices (product text, duration text, amount int) ON COMMIT DROP;
INSERT INTO launch_prices VALUES
  ('featured', '1d', 80), ('featured', '3d', 200), ('featured', '7d', 350), ('featured', '14d', 600), ('featured', '30d', 1000),
  ('premium', '1d', 150), ('premium', '3d', 350), ('premium', '7d', 600), ('premium', '14d', 1000), ('premium', '30d', 1800),
  ('top', '1d', 200), ('top', '3d', 500), ('top', '7d', 900), ('top', '14d', 1600), ('top', '30d', 2900),
  ('halo', '1d', 400), ('halo', '3d', 900), ('halo', '7d', 1700), ('halo', '14d', 2900), ('halo', '30d', 4900),
  ('flash_deal', '1d', 150), ('flash_deal', '3d', 300), ('flash_deal', '7d', 500),
  ('social_one', '3d', 400), ('social_one', '7d', 700), ('social_one', '14d', 1200), ('social_one', '30d', 2000),
  ('social_duo', '3d', 700), ('social_duo', '7d', 1200), ('social_duo', '14d', 2000), ('social_duo', '30d', 3500),
  ('social_tiktok', '3d', 600), ('social_tiktok', '7d', 1000), ('social_tiktok', '14d', 1700), ('social_tiktok', '30d', 2900),
  ('social_all', '3d', 1000), ('social_all', '7d', 1800), ('social_all', '14d', 3000), ('social_all', '30d', 4900);
INSERT INTO launch_prices
  SELECT p.key, v.d, v.a FROM ads.products p,
    (VALUES ('1d', 40), ('3d', 80), ('7d', 150), ('14d', 250), ('30d', 400)) AS v(d, a)
  WHERE p.kind = 'ribbon';

UPDATE ads.product_prices pp SET amount = lp.amount
  FROM launch_prices lp
 WHERE pp.product_key = lp.product AND pp.duration_key = lp.duration AND pp.country_code = 'AL' AND pp.sector_key IS NULL;

INSERT INTO ads.product_prices (product_key, duration_key, country_code, amount, currency)
SELECT lp.product, lp.duration, 'AL', lp.amount, 'EUR' FROM launch_prices lp
 WHERE NOT EXISTS (SELECT 1 FROM ads.product_prices pp WHERE pp.product_key = lp.product AND pp.duration_key = lp.duration
                     AND pp.country_code = 'AL' AND pp.sector_key IS NULL);

-- ---------------------------------------------------------------------------------------------------
-- Business banners
-- ---------------------------------------------------------------------------------------------------
UPDATE ads.banner_plans bp SET price_amount = v.a FROM (VALUES
  ('home.after_homes.7', 1500), ('home.after_homes.14', 2700), ('home.after_homes.30', 4500),
  ('home.after_vehicles.7', 1500), ('home.after_vehicles.14', 2700), ('home.after_vehicles.30', 4500),
  ('search.top.7', 1200), ('search.top.14', 2200), ('search.top.30', 3500),
  ('search.inline.7', 900), ('search.inline.14', 1600), ('search.inline.30', 2700),
  ('listing.sidebar.7', 900), ('listing.sidebar.14', 1600), ('listing.sidebar.30', 2700),
  ('listing.below_details.7', 700), ('listing.below_details.14', 1300), ('listing.below_details.30', 2300)
) AS v(k, a) WHERE bp.key = v.k;

-- Business social packages are sold per duration now.
CREATE TABLE ads.marketing_service_prices (
  service_key   text NOT NULL REFERENCES ads.marketing_services(key) ON UPDATE CASCADE ON DELETE CASCADE,
  days          smallint NOT NULL CHECK (days BETWEEN 1 AND 365),
  price_amount  bigint NOT NULL CHECK (price_amount >= 0),
  currency      char(3) NOT NULL DEFAULT 'EUR' REFERENCES geo.currencies(code),
  is_active     boolean NOT NULL DEFAULT true,
  PRIMARY KEY (service_key, days)
);

UPDATE ads.marketing_services SET price_amount = 1500 WHERE key = 'banner_design';
UPDATE ads.marketing_services SET is_active = false WHERE key IN ('social_trio', 'social_month');

INSERT INTO ads.marketing_services (key, kind, name_i18n, description_i18n, includes_i18n, channels, price_amount, delivery_hours, sort) VALUES
  ('social_tiktok', 'social',
   '{"en":"TikTok + 5 s AI video","sq":"TikTok + video AI 5 s","it":"TikTok + video AI 5 s","ar":"تيك توك + فيديو AI ٥ ثوانٍ"}',
   '{"en":"A 5-second video of your brand on TikTok and Reels.","sq":"Një video 5 sekondash e markës suaj në TikTok dhe Reels.","it":"Un video di 5 secondi del tuo marchio su TikTok e Reels.","ar":"فيديو ٥ ثوانٍ لعلامتك على تيك توك والريلز."}',
   '{"en":["5-second AI video","TikTok and Reels","Published within 48 hours"],"sq":["Video AI 5 sekonda","TikTok dhe Reels","Publikuar brenda 48 orëve"],"it":["Video AI di 5 secondi","TikTok e Reels","Pubblicato entro 48 ore"],"ar":["فيديو AI ٥ ثوانٍ","تيك توك والريلز","النشر خلال 48 ساعة"]}',
   '{tiktok}', 1000, 48, 35),
  ('social_all', 'social',
   '{"en":"All platforms","sq":"Të gjitha platformat","it":"Tutte le piattaforme","ar":"كل المنصات"}',
   '{"en":"Facebook, Instagram and TikTok with the 5-second AI video.","sq":"Facebook, Instagram dhe TikTok me videon AI 5 sekonda.","it":"Facebook, Instagram e TikTok con il video AI di 5 secondi.","ar":"فيسبوك وإنستجرام وتيك توك مع فيديو AI ٥ ثوانٍ."}',
   '{"en":["Facebook, Instagram and TikTok","5-second AI video","Posts and stories through the period"],"sq":["Facebook, Instagram dhe TikTok","Video AI 5 sekonda","Postime dhe story gjatë periudhës"],"it":["Facebook, Instagram e TikTok","Video AI di 5 secondi","Post e storie per tutto il periodo"],"ar":["فيسبوك وإنستجرام وتيك توك","فيديو AI ٥ ثوانٍ","منشورات وستوري طوال المدة"]}',
   '{facebook,instagram,tiktok}', 1800, 48, 40)
ON CONFLICT (key) DO NOTHING;

UPDATE ads.marketing_services SET
  includes_i18n = '{"en":["Designed posts and stories through the period","Facebook or Instagram","Professional copy"],"sq":["Postime dhe story gjatë periudhës","Facebook ose Instagram","Tekst profesional"],"it":["Post e storie per tutto il periodo","Facebook o Instagram","Testi professionali"],"ar":["منشورات وستوري طوال المدة","فيسبوك أو إنستجرام","نص دعائي احترافي"]}'
 WHERE key = 'social_one';
UPDATE ads.marketing_services SET
  includes_i18n = '{"en":["Posts and stories on both platforms","Designed for each feed","Professional copy"],"sq":["Postime dhe story në të dyja","Të përshtatura për secilën","Tekst profesional"],"it":["Post e storie su entrambe","Adattati a ogni feed","Testi professionali"],"ar":["منشورات وستوري على المنصتين","تصميم لكل منصة","نص دعائي احترافي"]}'
 WHERE key = 'social_duo';

INSERT INTO ads.marketing_service_prices (service_key, days, price_amount) VALUES
  ('social_one', 7, 700), ('social_one', 14, 1200), ('social_one', 30, 2000),
  ('social_duo', 7, 1200), ('social_duo', 14, 2000), ('social_duo', 30, 3500),
  ('social_tiktok', 7, 1000), ('social_tiktok', 14, 1700), ('social_tiktok', 30, 2900),
  ('social_all', 7, 1800), ('social_all', 14, 3000), ('social_all', 30, 4900)
ON CONFLICT (service_key, days) DO NOTHING;

-- Orders remember the price before the discount, and how long a social package runs.
ALTER TABLE ads.marketing_orders
  ADD COLUMN IF NOT EXISTS subtotal bigint NOT NULL DEFAULT 0 CHECK (subtotal >= 0),
  ADD COLUMN IF NOT EXISTS discount bigint NOT NULL DEFAULT 0 CHECK (discount >= 0),
  ADD COLUMN IF NOT EXISTS service_days smallint CHECK (service_days IS NULL OR service_days BETWEEN 1 AND 365),
  ADD COLUMN IF NOT EXISTS source_order_id uuid REFERENCES ads.orders(id);   -- social add-on bought with a listing promotion

-- ---------------------------------------------------------------------------------------------------
-- Launch discount: 50 % for 6 months, separately for listing promotions and for business marketing
-- ---------------------------------------------------------------------------------------------------
INSERT INTO admin.settings (key, value, description) VALUES
 ('promotions.launch_discount_pct', '50', 'Launch discount on listing promotions, percent (0 = off)'),
 ('promotions.launch_discount_until', '"2027-06-08T00:00:00Z"', 'Last moment the listing-promotion launch discount applies'),
 ('marketing.launch_discount_pct', '50', 'Launch discount on banners and marketing packages, percent (0 = off)'),
 ('marketing.launch_discount_until', '"2027-06-08T00:00:00Z"', 'Last moment the marketing launch discount applies'),
 ('promotions.allow_discount_stacking', 'false', 'Add the launch discount on top of other discounts (bundle). Off = the larger one applies')
ON CONFLICT (key) DO NOTHING;
