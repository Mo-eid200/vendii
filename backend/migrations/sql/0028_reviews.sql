-- Reviews after a completed deal: the review window setting, and the index the publisher job reads.
INSERT INTO admin.settings (key, value, description) VALUES
  ('reviews.window_days', '30', 'Days after a deal completes during which its people can review each other; pending reviews publish when it closes')
ON CONFLICT (key) DO NOTHING;

CREATE INDEX IF NOT EXISTS ix_reviews_pending ON reputation.reviews (publish_after) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS ix_reviews_deal ON reputation.reviews (deal_id) WHERE deal_id IS NOT NULL;

-- Italian labels for the review dimensions (the others shipped with 0004).
UPDATE reputation.dimensions SET label_i18n = label_i18n || jsonb_build_object('it', CASE key
  WHEN 'communication' THEN 'Comunicazione' WHEN 'accuracy' THEN 'Precisione' WHEN 'honesty' THEN 'Onestà'
  WHEN 'reliability' THEN 'Affidabilità' WHEN 'knowledge' THEN 'Conoscenza del mercato' WHEN 'cleanliness' THEN 'Pulizia'
  WHEN 'respect' THEN 'Rispetto della casa' ELSE label_i18n->>'en' END)
 WHERE NOT label_i18n ? 'it';
