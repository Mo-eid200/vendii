-- Listing chats open in the messages bar once the hub is connected.
--
-- The hub went live with "Where new listing chats open" still on VENDII's own messenger, so "Message the seller"
-- opened the /inbox page and the bar's Listings tab stayed empty. Where the hub is connected, new listing chats now
-- open in the bar, for the buyer and the seller. Chats that already exist stay where they are, and the setting can
-- still be turned back in Platform → Messaging.
UPDATE admin.settings
   SET value = '"qpip"', updated_at = now()
 WHERE key = 'messaging.provider'
   AND value = '"vendii"'
   AND EXISTS (SELECT 1 FROM integrations.qpip_hub);

UPDATE admin.settings
   SET description = 'Where a new listing chat opens: qpip (the messages bar, the default once the hub is connected) or vendii (VENDII''s own messenger)'
 WHERE key = 'messaging.provider';
