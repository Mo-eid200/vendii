-- 0048: skins for the messages bar.
--
-- The bar comes in five looks: neon (the Q-pip spectrum, dark or light with the site's theme), aurora, sunset, ocean
-- and glass (light). The owner picks the site's default in the dashboard (Communications center); each account can
-- choose its own in its Communications center, or leave it empty to follow the site's.
INSERT INTO admin.settings (key, value, description) VALUES
  ('messaging.dock_skin', '"neon"', 'Default look of the messages bar: neon, aurora, sunset, ocean or glass')
ON CONFLICT (key) DO NOTHING;

ALTER TABLE messaging.presence
  ADD COLUMN dock_skin text CHECK (dock_skin IN ('neon','aurora','sunset','ocean','glass'));
