-- =============================================================================
-- VENDII — 0005 Owner Dashboard
-- Permission model, default homepage, public site settings, timestamps on admin tables.
-- =============================================================================

-- Permissions are '<area>.read' / '<area>.write' ('write' implies 'read'; '<area>.*' = both; '*' = all).
-- Areas: catalog geo i18n users listings messaging trust reputation deals bookings finance ads
--        homepage settings staff ai system
UPDATE admin.staff_roles SET permissions = '{*}' WHERE key = 'owner';
UPDATE admin.staff_roles SET name = 'Administrator', permissions =
  '{catalog.write,geo.write,i18n.write,users.write,listings.write,messaging.write,trust.write,reputation.write,deals.write,bookings.write,finance.read,ads.write,homepage.write,settings.write,ai.write,system.read,staff.read}'
 WHERE key = 'admin';
UPDATE admin.staff_roles SET permissions =
  '{listings.write,trust.write,reputation.write,messaging.read,users.read,catalog.read,geo.read}'
 WHERE key = 'moderator';
UPDATE admin.staff_roles SET permissions =
  '{users.read,listings.read,messaging.read,deals.read,bookings.read,trust.read,catalog.read,geo.read}'
 WHERE key = 'support';
UPDATE admin.staff_roles SET permissions = '{finance.write,deals.read,bookings.read,users.read,ads.read}'
 WHERE key = 'finance';
UPDATE admin.staff_roles SET permissions = '{catalog.write,geo.write,i18n.write,homepage.write,ads.read,listings.read}'
 WHERE key = 'content';
INSERT INTO admin.staff_roles (key, name, permissions) VALUES
  ('viewer', 'Read-only', '{catalog.read,geo.read,i18n.read,users.read,listings.read,trust.read,reputation.read,deals.read,bookings.read,ads.read,homepage.read,settings.read}')
ON CONFLICT (key) DO NOTHING;

-- Keep updated_at honest on admin tables edited from the dashboard.
SELECT core.add_touch_trigger('admin.settings');
SELECT core.add_touch_trigger('admin.feature_flags');
SELECT core.add_touch_trigger('admin.homepage_sections');

-- One section key per country/locale scope.
CREATE UNIQUE INDEX ux_homepage_key ON admin.homepage_sections
  (key, coalesce(country_code, '--'), coalesce(locale, '--'));

-- Moderation queue + dashboard counters.
CREATE INDEX ix_listings_review_queue ON listing.listings (created_at) WHERE status = 'pending_review';
CREATE INDEX ix_reports_open ON trust.reports (created_at) WHERE status = 'open';
CREATE INDEX ix_users_created ON identity.users (created_at);
CREATE INDEX ix_listings_created ON listing.listings (created_at);

-- Default homepage (fully editable in Dashboard → Website → Homepage sections).
INSERT INTO admin.homepage_sections (key, kind, config, sort_order) VALUES
 ('hero', 'hero', '{
    "title": {"en": "Find your next home or car in Albania", "sq": "Gjej shtëpinë ose makinën tënde të radhës në Shqipëri",
              "ar": "اعثر على منزلك أو سيارتك القادمة في ألبانيا", "it": "Trova la tua prossima casa o auto in Albania"},
    "subtitle": {"en": "Verified sellers. Safe messaging. Fair offers.", "sq": "Shitës të verifikuar. Mesazhe të sigurta. Oferta të drejta.",
                 "ar": "بائعون موثّقون. رسائل آمنة. عروض عادلة."}}', 10),
 ('sectors', 'category_grid', '{"title": {"en": "Browse", "sq": "Shfleto", "ar": "تصفّح"}, "depth": 2}', 20),
 ('latest', 'listing_rail', '{"title": {"en": "Fresh listings", "sq": "Njoftime të reja", "ar": "أحدث الإعلانات"},
    "query": {}, "sort": "newest", "limit": 8}', 30),
 ('homes_tirana', 'listing_rail', '{"title": {"en": "Homes in Tirana", "sq": "Banesa në Tiranë", "ar": "منازل في تيرانا"},
    "query": {"sector": "real_estate", "location": "al.tirana"}, "sort": "newest", "limit": 8}', 40),
 ('cars', 'listing_rail', '{"title": {"en": "Cars", "sq": "Makina", "ar": "سيارات"},
    "query": {"sector": "vehicles"}, "sort": "newest", "limit": 8}', 50),
 ('places', 'location_grid', '{"title": {"en": "Popular places", "sq": "Vende të kërkuara", "ar": "أماكن مطلوبة"}, "limit": 8}', 60);

-- Public site settings (exposed by /v1/site/config).
INSERT INTO admin.settings (key, value, description) VALUES
 ('site.support_email', '"support@vendii.com"', 'Shown in the footer and in emails'),
 ('site.support_phone', '"+355 4 000 0000"', 'Shown in the footer'),
 ('site.announcement', 'null', 'Banner text at the top of every page: {"en": "...", "sq": "...", "ar": "..."} or null'),
 ('site.social_links', '{}', '{"facebook": "...", "instagram": "...", "tiktok": "..."}')
ON CONFLICT (key) DO NOTHING;
