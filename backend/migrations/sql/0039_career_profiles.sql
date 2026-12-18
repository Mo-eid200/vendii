-- 0039 — Jobs, part 3: a person keeps one career profile (read from their CV, checked by them) and the
-- kind of work they want. The site uses it to fill applications and to show how well each job fits them.
--
-- The profile belongs to the person's own account, never to a business they act for, and it is private:
-- employers see only what the person sends with an application.

CREATE TABLE IF NOT EXISTS identity.career_profiles (
  account_id        uuid PRIMARY KEY REFERENCES identity.accounts(id) ON DELETE CASCADE,
  user_id           uuid NOT NULL REFERENCES identity.users(id) ON DELETE CASCADE,
  profile           jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(profile) = 'object'),
  cv_asset_id       uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  cv_name           text CHECK (char_length(cv_name) <= 160),
  target_roles      text[] NOT NULL DEFAULT '{}' CHECK (cardinality(target_roles) <= 5),
  location_ids      uuid[] NOT NULL DEFAULT '{}' CHECK (cardinality(location_ids) <= 5),
  work_modes        text[] NOT NULL DEFAULT '{}'
                    CHECK (work_modes <@ ARRAY['on_site','hybrid','remote']::text[]),
  employment_types  text[] NOT NULL DEFAULT '{}'
                    CHECK (employment_types <@ ARRAY['full_time','part_time','contract','freelance','internship','seasonal']::text[]),
  needs_visa        boolean NOT NULL DEFAULT false,   -- needs a visa or a work permit to take a job here
  created_at        timestamptz NOT NULL DEFAULT now(),
  updated_at        timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_career_profiles_user ON identity.career_profiles (user_id);
SELECT core.add_touch_trigger('identity.career_profiles');

-- How well the applicant fitted the job when they applied (0–100), for the employer's list later.
ALTER TABLE listing.job_applications ADD COLUMN IF NOT EXISTS match_score smallint
  CHECK (match_score BETWEEN 0 AND 100);
