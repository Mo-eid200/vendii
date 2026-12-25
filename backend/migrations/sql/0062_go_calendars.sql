-- VENDII Go calendar feeds: a private iCal address per stay room type and per rental car, so a host can show the
-- nights or hours taken on VENDII in Booking.com, Airbnb, Google Calendar or their own system. NULL: no feed.
ALTER TABLE booking.stay_room_types ADD COLUMN IF NOT EXISTS ical_token text UNIQUE
  CHECK (ical_token IS NULL OR ical_token ~ '^[A-Za-z0-9_-]{24,64}$');
ALTER TABLE booking.car_rental_terms ADD COLUMN IF NOT EXISTS ical_token text UNIQUE
  CHECK (ical_token IS NULL OR ical_token ~ '^[A-Za-z0-9_-]{24,64}$');
