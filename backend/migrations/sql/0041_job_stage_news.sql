-- 0041 — Jobs: tell applicants when a company moves them to another stage.
--
--  * notified_status: the last stage the applicant was told about. A worker tells them about the current stage
--    a few minutes after the company's last move, so a quick run of clicks (or an undo) sends one notification,
--    or none, instead of one per click.
--
-- Applications that exist today count as already told, so turning this on sends nothing about the past.

ALTER TABLE listing.job_applications ADD COLUMN IF NOT EXISTS notified_status text NOT NULL DEFAULT 'applied'
  CHECK (notified_status IN ('applied','shortlisted','interview','offer','hired','rejected','withdrawn'));
-- Bookkeeping only: the applications' own "last changed" time stays as it was.
ALTER TABLE listing.job_applications DISABLE TRIGGER trg_touch_updated_at;
UPDATE listing.job_applications SET notified_status = status WHERE notified_status <> status;
ALTER TABLE listing.job_applications ENABLE TRIGGER trg_touch_updated_at;

-- The worker only ever looks at applications whose stage changed since the applicant was last told.
CREATE INDEX IF NOT EXISTS ix_job_applications_stage_news ON listing.job_applications (status_changed_at)
  WHERE status <> notified_status;
