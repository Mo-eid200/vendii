-- Push notifications: browsers (Web Push, VAPID) now, the mobile apps (Expo / FCM / APNs tokens) later,
-- all in one table so a notification reaches every device a person signed in on.

CREATE TABLE notify.push_subscriptions (
  id            uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  user_id       uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  platform      text NOT NULL CHECK (platform IN ('web', 'expo', 'fcm', 'apns')),
  endpoint      text NOT NULL CHECK (length(endpoint) <= 1000),   -- web: push service URL; apps: device token
  p256dh        text CHECK (p256dh IS NULL OR length(p256dh) <= 200),
  auth          text CHECK (auth IS NULL OR length(auth) <= 100),
  user_agent    text CHECK (user_agent IS NULL OR length(user_agent) <= 300),
  failures      smallint NOT NULL DEFAULT 0,
  last_sent_at  timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (endpoint)
);
CREATE INDEX ix_push_user ON notify.push_subscriptions (user_id);
