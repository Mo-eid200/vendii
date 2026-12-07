-- =============================================================================
-- VENDII — 0017 Job applications: screening questions, CV-filled profiles, an applicants list
--  * A job post can carry up to 10 screening questions (yes/no or one choice), each optionally with the
--    answer the employer prefers. Applicants answer them when they apply.
--  * An application keeps the applicant's profile (filled from the CV, edited by the applicant), the
--    answers, the CV file and the conversation it started, so the employer can sort and shortlist.
-- =============================================================================

ALTER TABLE listing.listings ADD COLUMN IF NOT EXISTS screening jsonb NOT NULL DEFAULT '[]'::jsonb
  CHECK (jsonb_typeof(screening) = 'array' AND jsonb_array_length(screening) <= 10);

CREATE TABLE IF NOT EXISTS listing.job_applications (
  id                    uuid PRIMARY KEY DEFAULT core.uuid_v7(),
  listing_id            uuid NOT NULL REFERENCES listing.listings(id) ON DELETE CASCADE,
  applicant_account_id  uuid NOT NULL REFERENCES identity.accounts(id),
  applicant_user_id     uuid REFERENCES identity.users(id),
  conversation_id       uuid REFERENCES messaging.conversations(id) ON DELETE SET NULL,
  cv_asset_id           uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  profile               jsonb NOT NULL DEFAULT '{}'::jsonb,   -- name, contact, headline, experience, skills…
  answers               jsonb NOT NULL DEFAULT '[]'::jsonb,   -- [{id, answer}]
  matches               smallint NOT NULL DEFAULT 0,          -- answers equal to the preferred ones
  mismatches            smallint NOT NULL DEFAULT 0,
  note                  text NOT NULL DEFAULT '' CHECK (char_length(note) <= 2000),
  status                text NOT NULL DEFAULT 'applied'
                        CHECK (status IN ('applied','shortlisted','interview','offer','hired','rejected','withdrawn')),
  created_at            timestamptz NOT NULL DEFAULT now(),
  updated_at            timestamptz NOT NULL DEFAULT now(),
  UNIQUE (listing_id, applicant_account_id)
);
CREATE INDEX IF NOT EXISTS ix_job_applications_listing ON listing.job_applications (listing_id, created_at DESC);
SELECT core.add_touch_trigger('listing.job_applications');
