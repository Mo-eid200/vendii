-- Sold and rented listings leave the site on their own after a while, and people choose which emails they get.
--
-- A listing marked sold or rented stays visible to its owner (and in the owner's list) for a set number of days,
-- then it is removed (archived) automatically. Staff can change how long in the admin under Platform settings.
-- Email preferences use the existing notify.preferences table; kind '*' is the "every optional email" switch.

INSERT INTO admin.settings (key, value, description) VALUES
 ('listing.sold_purge_days', '15',
  'Days a listing marked sold or rented stays in its owner''s list before it is removed from the site automatically.')
ON CONFLICT (key) DO NOTHING;

-- Finding the moment a listing was marked sold or rented, for the clean-up above.
CREATE INDEX IF NOT EXISTS ix_status_hist_closed ON listing.status_history (listing_id, changed_at DESC)
  WHERE to_status IN ('sold', 'rented');
