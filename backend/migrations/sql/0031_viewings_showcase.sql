-- Real estate: viewing requests and a listing's showcase (video tour, 3D tour, floor plans).
--
-- Viewings use the scheduling.appointments table that has been here since the start. A buyer asks for a slot, the
-- seller (or the broker managing the listing) confirms it, proposes another time or declines. Whoever must answer
-- next is the participant whose response is 'pending'. Two confirmed viewings of one listing can never overlap,
-- and one buyer has at most one open request per listing. The reminder goes out once, the day before.
--
-- The showcase holds links (YouTube or Vimeo for the video, Matterport, Kuula, Klapty or YouTube for the 3D tour),
-- never uploaded video: a video file would need transcoding and its location data removed first.

ALTER TABLE scheduling.appointments
  ADD COLUMN IF NOT EXISTS host_account_id uuid REFERENCES identity.accounts(id),
  ADD COLUMN IF NOT EXISTS reminder_sent_at timestamptz,
  ADD COLUMN IF NOT EXISTS cancelled_by uuid REFERENCES identity.accounts(id),
  ADD COLUMN IF NOT EXISTS cancel_reason text CHECK (char_length(cancel_reason) <= 500);

ALTER TABLE scheduling.appointments
  ADD CONSTRAINT ck_appt_notes_len CHECK (char_length(notes) <= 1000),
  ADD CONSTRAINT ex_appt_confirmed_overlap EXCLUDE USING gist (listing_id WITH =, time_range WITH &&)
    WHERE (status = 'confirmed' AND listing_id IS NOT NULL);

CREATE UNIQUE INDEX IF NOT EXISTS ux_appt_open_request ON scheduling.appointments (listing_id, organizer_account_id)
  WHERE status IN ('proposed', 'rescheduled') AND listing_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_appt_host ON scheduling.appointments (host_account_id, lower(time_range) DESC);
CREATE INDEX IF NOT EXISTS ix_appt_organizer ON scheduling.appointments (organizer_account_id, lower(time_range) DESC);
CREATE INDEX IF NOT EXISTS ix_appt_due ON scheduling.appointments (lower(time_range))
  WHERE status IN ('proposed', 'rescheduled', 'confirmed');
CREATE INDEX IF NOT EXISTS ix_availability_listing ON scheduling.availability (listing_id, weekday)
  WHERE listing_id IS NOT NULL;

CREATE TABLE IF NOT EXISTS listing.showcase (
  listing_id        uuid PRIMARY KEY REFERENCES listing.listings(id) ON DELETE CASCADE,
  video_url         text CHECK (video_url ~ '^https://' AND char_length(video_url) <= 300),
  tour_url          text CHECK (tour_url ~ '^https://' AND char_length(tour_url) <= 300),
  viewings_enabled  boolean NOT NULL DEFAULT true,
  virtual_viewings  boolean NOT NULL DEFAULT true,
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('listing.showcase');

CREATE TABLE IF NOT EXISTS listing.floor_plans (
  listing_id  uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  asset_id    uuid NOT NULL REFERENCES media.assets(id),
  position    smallint NOT NULL,
  label       text CHECK (char_length(label) <= 60),
  PRIMARY KEY (listing_id, asset_id)
);

INSERT INTO admin.settings (key, value, description) VALUES
 ('viewings.slot_minutes', '30', 'Length of one viewing slot, in minutes (15 to 120).'),
 ('viewings.horizon_days', '14', 'How many days ahead buyers can ask for a viewing (1 to 60).'),
 ('viewings.notice_hours', '12', 'The earliest a viewing can start, in hours from now (0 to 168).'),
 ('viewings.max_open_per_buyer', '10', 'Open viewing requests one buyer can have at once, across all listings.')
ON CONFLICT (key) DO NOTHING;
