-- 0040 — Jobs, part 4: hiring for companies.
--
--  * needs_visa: the applicant's own answer, when they apply, to "do you need a visa or a work permit to work
--    here?" (NULL when they didn't say). Employers who hire from abroad can see who needs one.
--  * team_note: a private note the hiring team keeps on an applicant. Only people who manage the job see it;
--    the applicant never does.
--  * status_changed_at: when the application last moved to another stage, so the board can show how long
--    someone has waited.

ALTER TABLE listing.job_applications ADD COLUMN IF NOT EXISTS needs_visa boolean;
ALTER TABLE listing.job_applications ADD COLUMN IF NOT EXISTS team_note text NOT NULL DEFAULT ''
  CHECK (char_length(team_note) <= 2000);
ALTER TABLE listing.job_applications ADD COLUMN IF NOT EXISTS status_changed_at timestamptz;

-- The hiring page counts applications per job and stage.
CREATE INDEX IF NOT EXISTS ix_job_applications_listing_status ON listing.job_applications (listing_id, status);
