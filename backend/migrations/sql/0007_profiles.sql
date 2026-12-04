-- 0007 — Public profiles: photos for every person, logos and covers for brokers, dealerships, stores, companies.
--
-- Profile data lives on identity.accounts (the thing that sells/buys), not on users (the login):
--   * individual accounts: private sellers/buyers and independent brokers — avatar photo
--   * organization accounts: agencies, dealerships, developers, stores, companies — logo (+ cover)
-- seller_type is the label shown to buyers. It is derived for organizations from organizations.kind and
-- chosen by individuals (private or broker). Brokers also get an identity.broker_profiles row (license).

ALTER TABLE media.assets DROP CONSTRAINT IF EXISTS assets_purpose_check;
ALTER TABLE media.assets ADD CONSTRAINT assets_purpose_check CHECK (purpose IN
  ('listing','avatar','logo','cover','message','deal_document','verification','ad_creative','review'));

ALTER TABLE identity.organizations
  ADD COLUMN logo_media_id uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  ADD COLUMN founded_year  smallint CHECK (founded_year BETWEEN 1800 AND 2100);

ALTER TABLE identity.organizations DROP CONSTRAINT IF EXISTS organizations_kind_check;
ALTER TABLE identity.organizations ADD CONSTRAINT organizations_kind_check CHECK (kind IN
  ('business','real_estate_agency','developer','dealership','car_rental','store',
   'property_manager','service_provider','other'));

ALTER TABLE identity.accounts
  ADD COLUMN seller_type     text NOT NULL DEFAULT 'private' CHECK (seller_type IN
                               ('private','broker','agency','developer','dealership','store','company')),
  ADD COLUMN cover_media_id  uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  ADD COLUMN tagline         text CHECK (char_length(tagline) <= 120),
  ADD COLUMN public_address  text CHECK (char_length(public_address) <= 200),   -- shown only if set (showroom / office)
  ADD COLUMN public_point_lat numeric(9,6), ADD COLUMN public_point_lng numeric(9,6),
  ADD COLUMN opening_hours   jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"mon":[["09:00","18:00"]], ...}
  ADD COLUMN social_links    jsonb NOT NULL DEFAULT '{}'::jsonb,   -- {"website":..,"facebook":..,"instagram":..,"tiktok":..}
  ADD COLUMN show_phone      boolean NOT NULL DEFAULT true,
  ADD COLUMN is_public       boolean NOT NULL DEFAULT true,
  ADD CONSTRAINT accounts_social_is_object CHECK (jsonb_typeof(social_links) = 'object'),
  ADD CONSTRAINT accounts_hours_is_object  CHECK (jsonb_typeof(opening_hours) = 'object');

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'accounts_avatar_media_fk') THEN
    ALTER TABLE identity.accounts ADD CONSTRAINT accounts_avatar_media_fk
      FOREIGN KEY (avatar_media_id) REFERENCES media.assets(id) ON DELETE SET NULL NOT VALID;
  END IF;
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

-- Organizations get a seller_type from what they are.
CREATE OR REPLACE FUNCTION identity.org_seller_type(kind text) RETURNS text
LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE kind
    WHEN 'real_estate_agency' THEN 'agency' WHEN 'property_manager' THEN 'agency'
    WHEN 'developer' THEN 'developer' WHEN 'dealership' THEN 'dealership' WHEN 'car_rental' THEN 'dealership'
    WHEN 'store' THEN 'store' ELSE 'company' END $$;

UPDATE identity.accounts a SET seller_type = identity.org_seller_type(o.kind)
  FROM identity.organizations o WHERE o.id = a.organization_id;

CREATE OR REPLACE FUNCTION identity.sync_org_seller_type() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  UPDATE identity.accounts SET seller_type = identity.org_seller_type(NEW.kind) WHERE organization_id = NEW.id;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_org_seller_type AFTER INSERT OR UPDATE OF kind ON identity.organizations
  FOR EACH ROW EXECUTE FUNCTION identity.sync_org_seller_type();

-- Individual accounts may not claim a business type; organizations may not claim 'private'.
CREATE OR REPLACE FUNCTION identity.check_seller_type() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.kind = 'individual' AND NEW.seller_type NOT IN ('private','broker') THEN
    RAISE EXCEPTION 'individual accounts can be private or broker' USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.kind = 'organization' AND NEW.organization_id IS NOT NULL THEN
    NEW.seller_type := (SELECT identity.org_seller_type(kind) FROM identity.organizations WHERE id = NEW.organization_id);
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER trg_account_seller_type BEFORE INSERT OR UPDATE OF seller_type, kind, organization_id ON identity.accounts
  FOR EACH ROW EXECUTE FUNCTION identity.check_seller_type();

-- Directory of professionals (brokers, agencies, dealerships, stores) by country and type.
CREATE INDEX ix_accounts_directory ON identity.accounts (country_code, seller_type)
  WHERE status = 'active' AND is_public AND seller_type <> 'private';

-- Labels for the new types (fallback translations; editable from the dashboard).
INSERT INTO i18n.ui_strings (namespace, key, locale, value) VALUES
  ('seller_type','private','en','Private seller'), ('seller_type','private','sq','Shitës privat'),
  ('seller_type','private','ar','بائع فردي'),     ('seller_type','private','it','Privato'),
  ('seller_type','broker','en','Broker'),          ('seller_type','broker','sq','Agjent'),
  ('seller_type','broker','ar','وسيط'),            ('seller_type','broker','it','Agente'),
  ('seller_type','agency','en','Real estate agency'), ('seller_type','agency','sq','Agjenci imobiliare'),
  ('seller_type','agency','ar','وكالة عقارية'),    ('seller_type','agency','it','Agenzia immobiliare'),
  ('seller_type','developer','en','Developer'),    ('seller_type','developer','sq','Zhvillues'),
  ('seller_type','developer','ar','مطوّر عقاري'),  ('seller_type','developer','it','Costruttore'),
  ('seller_type','dealership','en','Car dealership'), ('seller_type','dealership','sq','Autosallon'),
  ('seller_type','dealership','ar','معرض سيارات'), ('seller_type','dealership','it','Concessionaria'),
  ('seller_type','store','en','Store'),            ('seller_type','store','sq','Dyqan'),
  ('seller_type','store','ar','متجر'),             ('seller_type','store','it','Negozio'),
  ('seller_type','company','en','Company'),        ('seller_type','company','sq','Kompani'),
  ('seller_type','company','ar','شركة'),           ('seller_type','company','it','Azienda')
ON CONFLICT DO NOTHING;

INSERT INTO admin.settings (key, value, description) VALUES
  ('profiles.require_logo_for_business', 'true', 'Business accounts need a logo before their listings go live'),
  ('profiles.directory_enabled', 'true', 'Show the public directory of brokers, agencies, dealerships and stores')
ON CONFLICT (key) DO NOTHING;
