-- Listing lifetime: free listings 30 days, paid plans 6 months, a reminder before the end,
-- removal after a short grace period unless renewed.

ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS expiry_reminded_at timestamptz;

CREATE INDEX IF NOT EXISTS ix_listings_expiry_due ON listing.listings (expires_at)
  WHERE status IN ('active', 'expired');

UPDATE admin.settings SET value = '30', description = 'Days a free listing stays up (renewable)'
 WHERE key = 'listing.default_expiry_days';

INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.default_expiry_days', '30', 'Days a free listing stays up (renewable)'),
 ('listing.subscriber_expiry_days', '180', 'Days a listing stays up when the account has a paid plan'),
 ('listing.expiry_reminder_days', '3', 'Days before the end the owner is reminded to renew'),
 ('listing.expired_purge_days', '7', 'Days an expired listing waits for renewal before it is removed')
ON CONFLICT (key) DO NOTHING;
