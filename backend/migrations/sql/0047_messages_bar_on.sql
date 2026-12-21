-- 0047: the messages bar is on by default.
--
-- The owner's choice (21 Dec 2026): the floating messages bar, like LinkedIn's, is part of VENDII. It still shows only
-- once the messaging hub is connected, and only to signed-in people; each person can hide it on their own device in
-- the Communications center, and the owner can still turn it off in the dashboard (Communications center).
-- Only a value nobody has changed yet is switched.
UPDATE admin.settings SET value = 'true', description = 'Show the floating messages bar to signed-in people (needs the messaging hub; on by default)'
 WHERE key = 'messaging.dock' AND value = 'false'::jsonb AND updated_by IS NULL;
