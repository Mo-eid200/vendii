-- =============================================================================
-- VENDII — 0059 Airport and station pick-up and return for car rentals
--  * Every pick-up and return point says what it is (the owner's office, an airport, a station, a hotel or
--    somewhere else) and can carry its own fee: "Tirana airport, +€15". The fee is charged once for each end
--    of the rental that uses that point (pick-up at the airport and return at the airport: twice).
-- =============================================================================

ALTER TABLE booking.car_rental_points
  ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT 'office'
      CHECK (kind IN ('office', 'airport', 'station', 'port', 'hotel', 'other')),
  ADD COLUMN IF NOT EXISTS fee bigint CHECK (fee BETWEEN 0 AND 100000000);
