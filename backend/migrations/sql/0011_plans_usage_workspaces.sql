-- 0011: plans and quotas, monthly usage, and the Q-pip team workspace for business accounts.
--
--   * payment.plans gets a default (free) plan per audience and the entitlements the app enforces:
--       agent_negotiations  negotiations a VENDII agent may run per month (-1 = no limit)
--       ai_credits          AI replies by the personal assistant and message translations per month
--       workspace           team workspace (Q-pip) for business accounts
--       qpip_plan           the Q-pip plan the workspace runs on
--   * payment.subscriptions are monthly passes: paid up front, renewed by paying again, never charged
--     without the person pressing Pay. 'incomplete' = waiting for the payment.
--   * payment.usage counts per account, metric and calendar month (UTC); payment.usage_events makes each
--     charge idempotent (one negotiation is counted once, whatever retries happen).
--   * integrations.qpip_workspaces links a business account to its Q-pip company. The SSO and webhook
--     secrets are sealed with VENDII_INTEGRATIONS_ENC_KEY, never stored in clear.

-- -----------------------------------------------------------------------------------------------------------
-- Plans
-- -----------------------------------------------------------------------------------------------------------
ALTER TABLE payment.plans
  ADD COLUMN sort             int NOT NULL DEFAULT 0,
  ADD COLUMN is_default       boolean NOT NULL DEFAULT false,     -- what an account has without a subscription
  ADD COLUMN description_i18n jsonb NOT NULL DEFAULT '{}'::jsonb;
CREATE UNIQUE INDEX ux_plans_default ON payment.plans (audience) WHERE is_default AND is_active;

INSERT INTO payment.plans (key, name_i18n, description_i18n, audience, price_amount, currency, interval, entitlements,
                           sort, is_default) VALUES
  ('free', '{"en":"Free","sq":"Falas","it":"Gratis","ar":"مجاني"}',
   '{"en":"Listings, chat and the personal assistant, with a few agent negotiations each month.",
     "sq":"Njoftime, biseda dhe asistenti personal, me disa negociata me agjent çdo muaj.",
     "it":"Annunci, chat e assistente personale, con alcune trattative dell''agente ogni mese.",
     "ar":"إعلانات ومحادثات ومساعد شخصي، مع عدد قليل من مفاوضات الوكيل كل شهر."}',
   'individual', 0, 'EUR', 'month',
   '{"agent_negotiations":3,"ai_credits":100,"workspace":false,"qpip_plan":null}', 1, true),
  ('pro', '{"en":"Pro","sq":"Pro","it":"Pro","ar":"برو"}',
   '{"en":"For people who buy and sell often: more agent negotiations and AI replies.",
     "sq":"Për ata që blejnë dhe shesin shpesh: më shumë negociata me agjent dhe përgjigje AI.",
     "it":"Per chi compra e vende spesso: più trattative dell''agente e risposte AI.",
     "ar":"لمن يبيع ويشتري كثيرًا: مفاوضات وكيل وردود ذكاء اصطناعي أكثر."}',
   'individual', 990, 'EUR', 'month',
   '{"agent_negotiations":30,"ai_credits":3000,"workspace":false,"qpip_plan":null}', 2, false),
  ('business_free', '{"en":"Business Free","sq":"Biznes Falas","it":"Business Gratis","ar":"أعمال مجاني"}',
   '{"en":"A team workspace for up to 5 people, and a few agent negotiations each month.",
     "sq":"Hapësirë pune për ekip deri në 5 persona, dhe disa negociata me agjent çdo muaj.",
     "it":"Uno spazio di lavoro per un team fino a 5 persone e alcune trattative dell''agente ogni mese.",
     "ar":"مساحة عمل لفريق حتى 5 أشخاص، وعدد قليل من مفاوضات الوكيل كل شهر."}',
   'organization', 0, 'EUR', 'month',
   '{"agent_negotiations":5,"ai_credits":300,"workspace":true,"qpip_plan":"free"}', 10, true),
  ('business', '{"en":"Business","sq":"Biznes","it":"Business","ar":"أعمال"}',
   '{"en":"Up to 50 people, WhatsApp and Telegram in one inbox, calls with live translation, and many agent negotiations.",
     "sq":"Deri në 50 persona, WhatsApp dhe Telegram në një kuti, thirrje me përkthim të drejtpërdrejtë dhe shumë negociata me agjent.",
     "it":"Fino a 50 persone, WhatsApp e Telegram in un''unica casella, chiamate con traduzione dal vivo e molte trattative dell''agente.",
     "ar":"حتى 50 شخصًا، واتساب وتيليجرام في صندوق واحد، مكالمات بترجمة فورية، ومفاوضات وكيل كثيرة."}',
   'organization', 2900, 'EUR', 'month',
   '{"agent_negotiations":100,"ai_credits":20000,"workspace":true,"qpip_plan":"business"}', 11, false),
  ('business_max', '{"en":"Business Max","sq":"Biznes Max","it":"Business Max","ar":"أعمال ماكس"}',
   '{"en":"No limit on people or agent negotiations, for agencies and dealers.",
     "sq":"Pa kufi për persona apo negociata me agjent, për agjenci dhe tregtarë.",
     "it":"Nessun limite di persone o trattative dell''agente, per agenzie e concessionari.",
     "ar":"بلا حدود للأشخاص أو مفاوضات الوكيل، للوكالات والمعارض."}',
   'organization', 7900, 'EUR', 'month',
   '{"agent_negotiations":-1,"ai_credits":100000,"workspace":true,"qpip_plan":"enterprise"}', 12, false)
ON CONFLICT (key) DO NOTHING;

-- -----------------------------------------------------------------------------------------------------------
-- Subscriptions: monthly passes paid up front
-- -----------------------------------------------------------------------------------------------------------
ALTER TABLE payment.subscriptions DROP CONSTRAINT subscriptions_status_check;
ALTER TABLE payment.subscriptions
  ADD CONSTRAINT subscriptions_status_check
    CHECK (status IN ('incomplete','trialing','active','past_due','cancelled','expired')),
  ADD COLUMN public_code  text NOT NULL UNIQUE DEFAULT ('S-' || upper(substr(md5(random()::text), 1, 8))),
  ADD COLUMN user_id      uuid REFERENCES identity.users(id),
  ADD COLUMN payment_id   uuid REFERENCES payment.payments(id),
  ADD COLUMN amount       bigint NOT NULL DEFAULT 0,
  ADD COLUMN currency     char(3) REFERENCES geo.currencies(code),
  ADD COLUMN cancelled_at timestamptz,
  ADD COLUMN reminded_at  timestamptz;
CREATE INDEX ix_sub_account ON payment.subscriptions (account_id, created_at DESC);
CREATE INDEX ix_sub_period_end ON payment.subscriptions (current_period_end) WHERE status IN ('trialing','active','past_due');

-- -----------------------------------------------------------------------------------------------------------
-- Usage
-- -----------------------------------------------------------------------------------------------------------
CREATE TABLE payment.usage (
  account_id  uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  metric      text NOT NULL CHECK (metric IN ('agent_negotiations','ai_credits')),
  period      date NOT NULL CHECK (extract(day FROM period) = 1),   -- first day of the month (UTC)
  used        int NOT NULL DEFAULT 0 CHECK (used >= 0),
  updated_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, metric, period)
);

CREATE TABLE payment.usage_events (
  id          uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id  uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  metric      text NOT NULL,
  period      date NOT NULL,
  amount      int NOT NULL CHECK (amount > 0),
  ref         text NOT NULL,                     -- 'negotiation:<id>:buyer', 'translate:<message>:<locale>', ...
  created_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (account_id, metric, ref)
);
CREATE INDEX ix_usage_events_acc ON payment.usage_events (account_id, created_at DESC);

-- Who was told their quota ran out this month (one notification per metric per month).
CREATE TABLE payment.quota_alerts (
  account_id  uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  metric      text NOT NULL,
  period      date NOT NULL,
  created_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (account_id, metric, period)
);

-- -----------------------------------------------------------------------------------------------------------
-- Q-pip team workspace (business accounts)
-- -----------------------------------------------------------------------------------------------------------
CREATE SCHEMA IF NOT EXISTS integrations;

CREATE TABLE integrations.qpip_workspaces (
  account_id         uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  tenant_id          text NOT NULL UNIQUE,         -- the Q-pip company id
  plan_id            text NOT NULL,
  status             text NOT NULL DEFAULT 'active' CHECK (status IN ('active','suspended')),
  sso_secret_enc     bytea NOT NULL,
  webhook_id         text,
  webhook_secret_enc bytea,
  last_synced_at     timestamptz,
  last_error         text,
  created_by         uuid REFERENCES identity.users(id),
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now()
);
SELECT core.add_touch_trigger('integrations.qpip_workspaces');

-- Webhook events already handled (Q-pip retries carry the same event id).
CREATE TABLE integrations.inbound_events (
  provider     text NOT NULL,
  event_id     text NOT NULL,
  received_at  timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (provider, event_id)
);

INSERT INTO admin.settings (key, value, description) VALUES
  ('billing.ai_cost_reply', '1', 'AI credits one AI-written assistant reply uses'),
  ('billing.ai_cost_translate', '1', 'AI credits one message translation uses'),
  ('billing.renewal_reminder_days', '3', 'Days before a paid plan ends that the account is reminded to renew'),
  ('qpip.support_tenant_id', '""', 'Q-pip company id of VENDII''s own support team; empty hides the support chat button')
ON CONFLICT (key) DO NOTHING;
