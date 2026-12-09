-- =============================================================================
-- 0024 — listing photos carry the VENDII mark (the stored original stays clean)
-- =============================================================================
INSERT INTO admin.settings (key, value, description) VALUES
 ('media.watermark_listings', 'true', 'Put the VENDII mark in the corner of listing photos buyers see (card and full size)')
ON CONFLICT (key) DO NOTHING;
