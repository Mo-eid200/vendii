-- Listings take 8 photos on the free plans (was 4) and one short video (up to 30 seconds) on every plan.
--
-- Only plans still on the old default of 4 move to 8: a value the owner set by hand in the owner dashboard
-- (Finance → Subscription plans) stays as it is. Paid plans already allow 20 to 40 photos.
-- The video limits live in admin settings so they can be changed without a release.

UPDATE payment.plans
   SET entitlements = jsonb_set(entitlements, '{photos_per_listing}', '8'::jsonb)
 WHERE entitlements -> 'photos_per_listing' = '4'::jsonb;

INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.max_videos',        '1',  'Videos a listing may have (shown after the photos)'),
 ('listing.video_max_seconds', '30', 'Longest listing video, in seconds (checked from the file itself)')
ON CONFLICT (key) DO NOTHING;
