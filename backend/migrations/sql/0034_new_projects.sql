-- New projects (off-plan): a developer's or agency's building or compound, its units (ordinary listings linked to
-- it), payment plan, construction stage and progress updates. Units stay normal listings, so search, chat,
-- viewings, leads and verification keep working for them unchanged.

CREATE TABLE IF NOT EXISTS listing.projects (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  account_id         uuid NOT NULL REFERENCES identity.accounts(id) ON DELETE CASCADE,
  created_by_user_id uuid NOT NULL REFERENCES identity.users(id),
  slug               text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9]+(-[a-z0-9]+)*$' AND char_length(slug) BETWEEN 3 AND 80),
  name               text NOT NULL CHECK (char_length(name) BETWEEN 3 AND 120),
  summary            text CHECK (char_length(summary) <= 300),
  description        text CHECK (char_length(description) <= 8000),
  original_locale    text NOT NULL DEFAULT 'sq',
  country_code       char(2) NOT NULL REFERENCES geo.countries(code),
  location_id        uuid REFERENCES geo.locations(id),
  address            text CHECK (char_length(address) <= 200),
  lat                numeric(9, 6) CHECK (lat BETWEEN -90 AND 90),
  lng                numeric(9, 6) CHECK (lng BETWEEN -180 AND 180),
  stage              text NOT NULL DEFAULT 'planned' CHECK (stage IN ('planned', 'under_construction', 'completed')),
  progress           smallint NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
  starts_on          date,
  handover_on        date,
  units_total        int CHECK (units_total BETWEEN 1 AND 100000),
  floors             smallint CHECK (floors BETWEEN 1 AND 200),
  amenities          text[] NOT NULL DEFAULT '{}',
  payment_plan       jsonb NOT NULL DEFAULT '[]'::jsonb CHECK (jsonb_typeof(payment_plan) = 'array'),
  video_url          text CHECK (char_length(video_url) <= 500),
  tour_url           text CHECK (char_length(tour_url) <= 500),
  cover_media_id     uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  photo_ids          uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(photo_ids) <= 30),
  status             text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'published', 'hidden')),
  hidden_reason      text CHECK (char_length(hidden_reason) <= 300),
  published_at       timestamptz,
  created_at         timestamptz NOT NULL DEFAULT now(),
  updated_at         timestamptz NOT NULL DEFAULT now(),
  CHECK ((lat IS NULL) = (lng IS NULL)),
  CHECK (status <> 'published' OR published_at IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS ix_projects_account ON listing.projects (account_id, created_at DESC);
CREATE INDEX IF NOT EXISTS ix_projects_public ON listing.projects (country_code, published_at DESC) WHERE status = 'published';
CREATE INDEX IF NOT EXISTS ix_projects_location ON listing.projects (location_id) WHERE status = 'published';

DROP TRIGGER IF EXISTS trg_touch_updated_at ON listing.projects;
SELECT core.add_touch_trigger('listing.projects');

CREATE TABLE IF NOT EXISTS listing.project_updates (
  id                 uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  project_id         uuid NOT NULL REFERENCES listing.projects(id) ON DELETE CASCADE,
  created_by_user_id uuid NOT NULL REFERENCES identity.users(id),
  happened_on        date NOT NULL,
  progress           smallint CHECK (progress BETWEEN 0 AND 100),
  title              text NOT NULL CHECK (char_length(title) BETWEEN 3 AND 120),
  body               text CHECK (char_length(body) <= 2000),
  photo_ids          uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(photo_ids) <= 10),
  created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS ix_project_updates ON listing.project_updates (project_id, happened_on DESC, created_at DESC);

ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS project_id uuid REFERENCES listing.projects(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_listings_project ON listing.listings (project_id) WHERE project_id IS NOT NULL;

INSERT INTO admin.settings (key, value, description) VALUES
  ('projects.max_per_account', '50', 'How many new projects one developer or agency account can have.')
ON CONFLICT (key) DO NOTHING;
