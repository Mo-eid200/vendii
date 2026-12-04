-- 0008 — Promotions a seller can buy, and ad slots the owner can fill.
--
-- What a seller buys for one listing is an ORDER of items; each item is a PRODUCT for a DURATION:
--   * tier    — one visibility level: Featured (1, blue), Premium (2, orange), Top (3, red),
--               Halo (4, VENDII-only: wide animated card, first slot, homepage spotlight, saved-search push)
--   * ribbon  — a short message strip on the photo ("Urgent sale", "No commission", ...)
--   * flash   — a time-limited lower price with a countdown; needs the new price
-- Prices live in a matrix: product × duration × country (× sector), set from the Owner Dashboard.
-- A paid order turns into BOOSTS (one per item, with its time window). Listings carry the highest
-- active tier in listing.listings.promotion_level; the search card carries tier, ribbons and flash.
--
-- Ad slots: ads.placements gains a source (house banners, Google AdSense, or house first then Google)
-- and ads.house_banners holds the site's own banners with schedule, targeting and counters.

-- ---------------------------------------------------------------------------------------------------
-- Durations and products
-- ---------------------------------------------------------------------------------------------------
CREATE TABLE ads.durations (
  key          text PRIMARY KEY CHECK (key ~ '^[0-9]+[hd]$'),
  hours        int  NOT NULL CHECK (hours BETWEEN 1 AND 24 * 365),
  label_i18n   jsonb NOT NULL,
  sort_order   smallint NOT NULL DEFAULT 0,
  is_active    boolean NOT NULL DEFAULT true
);

CREATE TABLE ads.products (
  key               text PRIMARY KEY CHECK (key ~ '^[a-z][a-z0-9_]{1,39}$'),
  kind              text NOT NULL CHECK (kind IN ('tier', 'ribbon', 'flash')),
  level             smallint CHECK (level BETWEEN 1 AND 4),
  name_i18n         jsonb NOT NULL,
  description_i18n  jsonb NOT NULL DEFAULT '{}'::jsonb,
  ribbon_i18n       jsonb NOT NULL DEFAULT '{}'::jsonb,   -- the words on the strip
  tone              text NOT NULL DEFAULT 'ink'
                    CHECK (tone IN ('blue', 'orange', 'red', 'halo', 'ink', 'signal', 'violet', 'teal', 'rose')),
  benefits          text[] NOT NULL DEFAULT '{}',
  allowed_durations text[] NOT NULL DEFAULT '{}',          -- empty = every active duration
  sort_order        smallint NOT NULL DEFAULT 0,
  is_active         boolean NOT NULL DEFAULT true,
  CHECK ((kind = 'tier') = (level IS NOT NULL))
);
CREATE UNIQUE INDEX ux_products_tier_level ON ads.products (level) WHERE kind = 'tier' AND is_active;

CREATE TABLE ads.product_prices (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  product_key   text NOT NULL REFERENCES ads.products(key) ON UPDATE CASCADE,
  duration_key  text NOT NULL REFERENCES ads.durations(key) ON UPDATE CASCADE,
  country_code  char(2) NOT NULL REFERENCES geo.countries(code),
  sector_key    text REFERENCES catalog.sectors(key),       -- NULL = every sector
  amount        bigint NOT NULL CHECK (amount >= 0),         -- minor units
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  active_from   timestamptz NOT NULL DEFAULT now(),
  active_to     timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (active_to IS NULL OR active_to > active_from)
);
CREATE INDEX ix_product_prices_lookup ON ads.product_prices (product_key, duration_key, country_code, sector_key);

-- ---------------------------------------------------------------------------------------------------
-- Orders, items, boosts
-- ---------------------------------------------------------------------------------------------------
CREATE TABLE ads.orders (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  public_code   text NOT NULL UNIQUE DEFAULT ('P-' || upper(substr(md5(random()::text), 1, 8))),
  account_id    uuid NOT NULL REFERENCES identity.accounts(id),
  user_id       uuid REFERENCES identity.users(id),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  country_code  char(2) NOT NULL REFERENCES geo.countries(code),
  status        text NOT NULL DEFAULT 'pending_payment'
                CHECK (status IN ('pending_payment', 'paid', 'cancelled', 'expired', 'refunded')),
  currency      char(3) NOT NULL REFERENCES geo.currencies(code),
  subtotal      bigint NOT NULL CHECK (subtotal >= 0),
  discount      bigint NOT NULL DEFAULT 0 CHECK (discount >= 0),
  total         bigint NOT NULL CHECK (total >= 0),
  payment_id    uuid REFERENCES payment.payments(id),
  paid_at       timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (total = subtotal - discount)
);
CREATE INDEX ix_orders_account ON ads.orders (account_id, created_at DESC);
CREATE INDEX ix_orders_listing ON ads.orders (listing_id);
SELECT core.add_touch_trigger('ads.orders');

CREATE TABLE ads.order_items (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  order_id      uuid NOT NULL REFERENCES ads.orders(id) ON DELETE CASCADE,
  product_key   text NOT NULL REFERENCES ads.products(key) ON UPDATE CASCADE,
  duration_key  text NOT NULL REFERENCES ads.durations(key) ON UPDATE CASCADE,
  hours         int NOT NULL CHECK (hours > 0),
  amount        bigint NOT NULL CHECK (amount >= 0),
  options       jsonb NOT NULL DEFAULT '{}'::jsonb   -- flash: {"price_amount": .., "original_amount": ..}
);
CREATE INDEX ix_order_items_order ON ads.order_items (order_id);

CREATE TABLE ads.boosts (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id    uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  order_item_id uuid NOT NULL UNIQUE REFERENCES ads.order_items(id) ON DELETE CASCADE,
  product_key   text NOT NULL REFERENCES ads.products(key) ON UPDATE CASCADE,
  kind          text NOT NULL CHECK (kind IN ('tier', 'ribbon', 'flash')),
  level         smallint,
  period        tstzrange NOT NULL,
  options       jsonb NOT NULL DEFAULT '{}'::jsonb,
  status        text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'cancelled', 'refunded')),
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_boosts_listing ON ads.boosts USING gist (listing_id, period);
CREATE INDEX ix_boosts_ends ON ads.boosts (upper(period)) WHERE status = 'active';

-- Remember which boost state each listing was last indexed with, so the minute job only touches changes.
ALTER TABLE listing.listings ADD COLUMN promo_signature text;

-- Payments for promotions point at an ad order.
ALTER TABLE payment.payments DROP CONSTRAINT IF EXISTS payments_purpose_check;
ALTER TABLE payment.payments ADD CONSTRAINT payments_purpose_check CHECK (purpose IN
  ('promotion', 'subscription', 'booking', 'reservation_deposit', 'commission', 'service', 'ad_campaign'));

-- The first-generation packages are replaced by products × durations.
UPDATE ads.packages SET is_active = false;

-- ---------------------------------------------------------------------------------------------------
-- Ad slots: house banners and Google AdSense
-- ---------------------------------------------------------------------------------------------------
ALTER TABLE ads.placements
  ADD COLUMN source         text NOT NULL DEFAULT 'house'
                            CHECK (source IN ('off', 'house', 'google', 'house_then_google')),
  ADD COLUMN google_client  text CHECK (google_client IS NULL OR google_client ~ '^ca-pub-[0-9]{10,20}$'),
  ADD COLUMN google_slot    text CHECK (google_slot IS NULL OR google_slot ~ '^[0-9]{6,12}$'),
  ADD COLUMN every_n        smallint NOT NULL DEFAULT 8 CHECK (every_n BETWEEN 3 AND 50),  -- search: one slot per N cards
  ADD COLUMN countries      text[] NOT NULL DEFAULT '{}';   -- empty = everywhere

CREATE TABLE ads.house_banners (
  id             uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  placement_key  text NOT NULL REFERENCES ads.placements(key) ON UPDATE CASCADE,
  name           text NOT NULL,                              -- internal
  title_i18n     jsonb NOT NULL,
  body_i18n      jsonb NOT NULL DEFAULT '{}'::jsonb,
  cta_i18n       jsonb NOT NULL DEFAULT '{}'::jsonb,
  image_url      text CHECK (image_url IS NULL OR image_url ~ '^(https://|/)'),
  link_url       text NOT NULL CHECK (link_url ~ '^(https://|/)'),
  tone           text NOT NULL DEFAULT 'cobalt' CHECK (tone IN ('cobalt', 'night', 'signal', 'violet', 'teal', 'rose')),
  sponsor        text,                                       -- shown as "Sponsored by …" when set
  countries      text[] NOT NULL DEFAULT '{}',
  locales        text[] NOT NULL DEFAULT '{}',
  sectors        text[] NOT NULL DEFAULT '{}',
  weight         smallint NOT NULL DEFAULT 10 CHECK (weight BETWEEN 1 AND 100),
  starts_at      timestamptz NOT NULL DEFAULT now(),
  ends_at        timestamptz,
  is_active      boolean NOT NULL DEFAULT true,
  impressions    bigint NOT NULL DEFAULT 0,
  clicks         bigint NOT NULL DEFAULT 0,
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_house_banners_live ON ads.house_banners (placement_key) WHERE is_active;
SELECT core.add_touch_trigger('ads.house_banners');

INSERT INTO ads.placements (key, page, format, sizes, max_items, frequency_cap_per_day, source, every_n) VALUES
  ('home.between_rails', 'home', 'banner_wide', '{"desktop":{"w":1200,"h":200},"mobile":{"w":360,"h":200}}', 1, 6, 'house', 8),
  ('search.inline', 'search', 'native_card', '{"desktop":{"w":300,"h":360},"mobile":{"w":360,"h":360}}', 3, 12, 'house', 8),
  ('listing.sidebar', 'listing_detail', 'banner_square', '{"desktop":{"w":360,"h":300},"mobile":{"w":360,"h":300}}', 1, 8, 'house', 8)
ON CONFLICT (key) DO NOTHING;

-- ---------------------------------------------------------------------------------------------------
-- Seed: durations, products, Albanian prices (EUR), one friendly house banner per slot
-- ---------------------------------------------------------------------------------------------------
INSERT INTO ads.durations (key, hours, label_i18n, sort_order) VALUES
  ('1d',  24,  '{"en":"1 day","sq":"1 ditë","ar":"يوم واحد","it":"1 giorno"}', 1),
  ('3d',  72,  '{"en":"3 days","sq":"3 ditë","ar":"3 أيام","it":"3 giorni"}', 2),
  ('7d',  168, '{"en":"1 week","sq":"1 javë","ar":"أسبوع","it":"1 settimana"}', 3),
  ('14d', 336, '{"en":"2 weeks","sq":"2 javë","ar":"أسبوعين","it":"2 settimane"}', 4),
  ('30d', 720, '{"en":"1 month","sq":"1 muaj","ar":"شهر","it":"1 mese"}', 5);

INSERT INTO ads.products (key, kind, level, name_i18n, description_i18n, ribbon_i18n, tone, benefits, allowed_durations, sort_order) VALUES
  ('featured', 'tier', 1,
   '{"en":"Featured","sq":"I veçuar","ar":"مميّز","it":"In evidenza"}',
   '{"en":"Blue ribbon and a lift above regular listings.","sq":"Shirit blu dhe ngritje mbi njoftimet e zakonshme.","ar":"شريط أزرق ويظهر فوق الإعلانات العادية.","it":"Nastro blu e più visibilità."}',
   '{"en":"Featured","sq":"I veçuar","ar":"مميّز","it":"In evidenza"}', 'blue',
   '{rank_boost,ribbon}', '{}', 1),
  ('premium', 'tier', 2,
   '{"en":"Premium","sq":"Premium","ar":"بريميوم","it":"Premium"}',
   '{"en":"Orange ribbon, highlighted card, eligible for homepage rails.","sq":"Shirit portokalli, kartë e theksuar, në faqen kryesore.","ar":"شريط برتقالي، كارت مميّز بإطار، ويظهر في الصفحة الرئيسية.","it":"Nastro arancione, scheda evidenziata, in homepage."}',
   '{"en":"Premium","sq":"Premium","ar":"بريميوم","it":"Premium"}', 'orange',
   '{rank_boost,ribbon,highlight,homepage}', '{}', 2),
  ('top', 'tier', 3,
   '{"en":"Top","sq":"Top","ar":"توب","it":"Top"}',
   '{"en":"Red ribbon and the first places in search above every regular result.","sq":"Shirit i kuq dhe vendet e para në kërkim.","ar":"شريط أحمر وأول الأماكن في نتائج البحث فوق كل الإعلانات العادية.","it":"Nastro rosso e i primi posti nella ricerca."}',
   '{"en":"Top","sq":"Top","ar":"توب","it":"Top"}', 'red',
   '{rank_boost,ribbon,highlight,homepage,pinned}', '{}', 3),
  ('halo', 'tier', 4,
   '{"en":"VENDII Halo","sq":"VENDII Halo","ar":"هالة VENDII","it":"VENDII Halo"}',
   '{"en":"Only on VENDII: a double-width card with a living halo, the very first slot, the homepage spotlight, and an instant alert to every buyer whose saved search matches.","sq":"Vetëm në VENDII: kartë e dyfishtë me hale, vendi i parë, vitrina e faqes kryesore dhe njoftim i menjëhershëm për blerësit që kërkojnë pikërisht këtë.","ar":"حصريًا على VENDII: كارت بعرض مضاعف بهالة متحركة، أول مكان في النتائج، واجهة الصفحة الرئيسية، وتنبيه فوري لكل مشتري عنده بحث محفوظ مطابق.","it":"Solo su VENDII: scheda doppia con alone, primo posto, vetrina in homepage e avviso immediato a chi cerca proprio questo."}',
   '{"en":"Halo","sq":"Halo","ar":"هالة","it":"Halo"}', 'halo',
   '{rank_boost,ribbon,highlight,homepage,pinned,spotlight,double_width,saved_search_push}', '{}', 4),
  ('urgent_sale', 'ribbon', NULL, '{"en":"Urgent sale","sq":"Shitje urgjente","ar":"بيع عاجل","it":"Vendita urgente"}', '{}',
   '{"en":"Urgent sale","sq":"Shitje urgjente","ar":"بيع عاجل","it":"Vendita urgente"}', 'rose', '{}', '{}', 10),
  ('new_price', 'ribbon', NULL, '{"en":"New price","sq":"Çmim i ri","ar":"سعر جديد","it":"Nuovo prezzo"}', '{}',
   '{"en":"New price","sq":"Çmim i ri","ar":"سعر جديد","it":"Nuovo prezzo"}', 'signal', '{}', '{}', 11),
  ('no_commission', 'ribbon', NULL, '{"en":"No commission","sq":"Pa komision","ar":"بدون عمولة","it":"Senza commissioni"}', '{}',
   '{"en":"No commission","sq":"Pa komision","ar":"بدون عمولة","it":"Senza commissioni"}', 'teal', '{}', '{}', 12),
  ('installments', 'ribbon', NULL, '{"en":"Installments","sq":"Me këste","ar":"تقسيط","it":"A rate"}', '{}',
   '{"en":"Installments","sq":"Me këste","ar":"تقسيط","it":"A rate"}', 'violet', '{}', '{}', 13),
  ('ready_to_move', 'ribbon', NULL, '{"en":"Ready to move in","sq":"Gati për banim","ar":"جاهز للسكن","it":"Pronto da abitare"}', '{}',
   '{"en":"Ready to move in","sq":"Gati për banim","ar":"جاهز للسكن","it":"Pronto da abitare"}', 'teal', '{}', '{}', 14),
  ('open_house', 'ribbon', NULL, '{"en":"Open house","sq":"Ditë e hapur","ar":"يوم معاينة مفتوح","it":"Open house"}', '{}',
   '{"en":"Open house","sq":"Ditë e hapur","ar":"يوم معاينة مفتوح","it":"Open house"}', 'ink', '{}', '{}', 15),
  ('first_owner', 'ribbon', NULL, '{"en":"First owner","sq":"Pronari i parë","ar":"المالك الأول","it":"Primo proprietario"}', '{}',
   '{"en":"First owner","sq":"Pronari i parë","ar":"المالك الأول","it":"Primo proprietario"}', 'ink', '{}', '{}', 16),
  ('flash_deal', 'flash', NULL, '{"en":"Flash deal","sq":"Ofertë flash","ar":"عرض فلاش","it":"Offerta lampo"}',
   '{"en":"A lower price for a short time, with a live countdown and the old price struck through.","sq":"Çmim më i ulët për pak kohë, me numërim mbrapsht.","ar":"سعر أقل لفترة قصيرة، بعدّاد تنازلي والسعر القديم مشطوب.","it":"Prezzo più basso per poco tempo, con conto alla rovescia."}',
   '{"en":"Flash deal","sq":"Ofertë flash","ar":"عرض فلاش","it":"Offerta lampo"}', 'signal', '{countdown}', '{1d,3d,7d}', 20);

-- Prices for Albania in EUR cents: product → 1d, 3d, 7d, 14d, 30d
INSERT INTO ads.product_prices (product_key, duration_key, country_code, amount, currency)
SELECT p.key, d.key, 'AL', v.amount, 'EUR'
FROM (VALUES
  ('featured', '{200,500,900,1500,2500}'::int[]),
  ('premium',  '{400,1000,1800,3000,5000}'::int[]),
  ('top',      '{700,1800,3200,5500,9000}'::int[]),
  ('halo',     '{1500,3900,6900,11900,19900}'::int[]),
  ('urgent_sale',   '{100,250,400,700,1200}'::int[]),
  ('new_price',     '{100,250,400,700,1200}'::int[]),
  ('no_commission', '{100,250,400,700,1200}'::int[]),
  ('installments',  '{100,250,400,700,1200}'::int[]),
  ('ready_to_move', '{100,250,400,700,1200}'::int[]),
  ('open_house',    '{100,250,400,700,1200}'::int[]),
  ('first_owner',   '{100,250,400,700,1200}'::int[]),
  ('flash_deal',    '{300,700,1200}'::int[])
) AS t(product, prices)
JOIN ads.products p ON p.key = t.product
JOIN LATERAL (SELECT key, sort_order FROM ads.durations
              WHERE p.allowed_durations = '{}' OR key = ANY (p.allowed_durations) ORDER BY sort_order) d ON true
JOIN LATERAL (SELECT t.prices[(SELECT count(*) FROM ads.durations d2
                               WHERE (p.allowed_durations = '{}' OR d2.key = ANY (p.allowed_durations))
                                 AND d2.sort_order <= d.sort_order)] AS amount) v ON v.amount IS NOT NULL;

INSERT INTO ads.house_banners (placement_key, name, title_i18n, body_i18n, cta_i18n, link_url, tone) VALUES
  ('home.between_rails', 'Sell faster with Halo',
   '{"en":"Put your listing in the halo","sq":"Vendose njoftimin në hale","ar":"خلّي إعلانك في الهالة","it":"Metti il tuo annuncio nell''alone"}',
   '{"en":"Double-width card, first place, and an instant alert to matching buyers.","sq":"Kartë e dyfishtë, vendi i parë dhe njoftim për blerësit.","ar":"كارت بعرض مضاعف، أول مكان، وتنبيه فوري للمشترين المهتمين.","it":"Scheda doppia, primo posto e avviso agli acquirenti."}',
   '{"en":"Promote a listing","sq":"Promovo një njoftim","ar":"روّج لإعلان","it":"Promuovi un annuncio"}',
   '/account/listings', 'night'),
  ('search.inline', 'Import your ad',
   '{"en":"Already listed somewhere else?","sq":"E ke njoftimin diku tjetër?","ar":"إعلانك منشور في مكان تاني؟","it":"Annuncio già pubblicato altrove?"}',
   '{"en":"Paste the link — we fill in the details and photos for you.","sq":"Ngjit lidhjen — ne plotësojmë detajet dhe fotot.","ar":"حط الرابط — وإحنا نملا التفاصيل والصور.","it":"Incolla il link: compiliamo noi dettagli e foto."}',
   '{"en":"Import it","sq":"Importoje","ar":"استورده","it":"Importalo"}',
   '/sell?import=1', 'cobalt'),
  ('listing.sidebar', 'Get verified',
   '{"en":"Verified sellers get more replies","sq":"Shitësit e verifikuar marrin më shumë përgjigje","ar":"البائع الموثّق بيجيله ردود أكتر","it":"I venditori verificati ricevono più risposte"}',
   '{"en":"Confirm your phone on WhatsApp in a minute.","sq":"Konfirmo numrin në WhatsApp brenda një minute.","ar":"أكّد رقمك على واتساب في دقيقة.","it":"Conferma il numero su WhatsApp in un minuto."}',
   '{"en":"Verify now","sq":"Verifikohu tani","ar":"وثّق الآن","it":"Verifica ora"}',
   '/account/verification', 'teal');

-- Owner-editable settings
INSERT INTO admin.settings (key, value, description) VALUES
  ('promotions.max_ribbons', '2', 'How many ribbons one listing may show at the same time'),
  ('promotions.flash_min_discount_pct', '5', 'A flash deal must lower the price by at least this percent'),
  ('payments.provider', '"test"', 'Payment provider for promotions: test (no money moves), stripe, paysera'),
  ('site.default_theme', '"system"', 'Default colour theme: system, daylight, mist, dusk, midnight'),
  ('ads.label_sponsored', 'true', 'Label every ad slot as sponsored')
ON CONFLICT (key) DO NOTHING;
