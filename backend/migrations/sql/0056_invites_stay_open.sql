-- 0056: a team invitation stays open until it is accepted or withdrawn. It no longer runs out after 7 days, so a
-- colleague who opens their VENDII account later still finds it (in their notifications, once they prove the
-- address). expires_at stays for invitations that already carry one; new invitations leave it empty.
ALTER TABLE identity.organization_invites ALTER COLUMN expires_at DROP NOT NULL;
UPDATE identity.organization_invites SET expires_at = NULL WHERE accepted_at IS NULL AND revoked_at IS NULL;
