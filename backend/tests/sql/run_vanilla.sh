#!/usr/bin/env bash
# Rebuild a throwaway database on a vanilla PostgreSQL 16 (no PostGIS / pgvector) and run the
# invariant tests. For the full stack use `make db-test`, which runs against the docker image.
#   PGURL=postgresql://postgres@localhost/postgres ./tests/sql/run_vanilla.sh
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
sql="$here/../../migrations/sql"
db="${TEST_DB:-vendii_sqltest}"
psql_admin=(psql -v ON_ERROR_STOP=1 -q "${PGURL:-postgresql:///postgres}")
work="$(mktemp -d)"; trap 'rm -rf "$work"' EXIT

"${psql_admin[@]}" -c "DROP DATABASE IF EXISTS $db" -c "CREATE DATABASE $db"
python3 "$here/shim_for_vanilla_pg.py" "$sql"/0001_foundation.sql "$sql"/0002_seed.sql \
  "$sql"/0003_hardening.sql "$sql"/0004_reference_data.sql "$sql"/0005_admin.sql "$sql"/0006_multicountry_trust_import.sql "$sql"/0007_profiles.sql "$sql"/0008_promotions_and_ads.sql "$sql"/0009_agents_signin_legal.sql "$sql"/0010_messenger_presence_agents.sql "$sql"/0011_plans_usage_workspaces.sql "$sql"/0012_vehicles_rentals.sql "$sql"/0013_business_accounts.sql "$sql"/0014_jobs.sql "$sql"/0015_details_photos_nearby.sql "$sql"/0016_guided_posting.sql "$sql"/0017_job_applications.sql "$sql"/0018_listing_lifetime.sql "$sql"/0019_marketing.sql "$sql"/0020_push.sql "$sql"/0021_launch_pricing.sql "$sql"/0022_team_inbox.sql "$sql"/0023_listing_codes_autopublish.sql "$sql"/0024_watermark.sql "$sql"/0025_listing_groups_test_payments.sql "$sql"/0026_payments_lockdown.sql "$sql"/0027_invoices_email_log.sql "$sql"/0028_reviews.sql "$sql"/0029_vat_on_top.sql "$sql"/0030_sold_cleanup_email_prefs.sql "$sql"/0031_viewings_showcase.sql "$sql"/0032_listing_verification.sql "$sql"/0033_agency_tools.sql "$sql"/0034_new_projects.sql "$sql"/0035_rental_booking.sql "$sql"/0036_mediation.sql "$sql"/0037_company_phase1.sql "$sql"/0038_company_profile.sql "$sql"/0039_career_profiles.sql "$sql"/0040_hiring.sql "$sql"/0041_job_stage_news.sql "$sql"/0042_mediation_percent_fee.sql "$sql"/0043_agent_reply_delay.sql "$sql"/0044_agent_plan.sql "$sql"/0045_mediation_global_fee.sql "$sql"/0046_qpip_messaging_hub.sql "$sql"/0047_messages_bar_on.sql "$sql"/0048_messages_bar_skins.sql "$sql"/0049_company_staff_invites.sql "$sql"/0050_company_groups.sql "$sql"/0051_listing_chats_in_bar.sql "$sql"/0052_agent_first_step.sql "$sql"/0053_listing_chat_agent.sql "$sql"/0054_email_news.sql "$sql"/0055_inbox_tools.sql "$sql"/0056_listing_photos_video.sql "$sql"/0057_vehicle_parity.sql "$sql"/0058_car_rentals.sql "$sql"/0059_booking_points_fees.sql "$sql"/0060_booking_payouts.sql "$sql"/0061_stays.sql "$sql"/0062_go_calendars.sql > "$work/all.sql"
cp "$here/test_invariants.sql" "$work/"
chmod -R a+rX "$work"

target="${PGURL:-postgresql:///postgres}"; target="${target%/*}/$db"
psql -v ON_ERROR_STOP=1 -q "$target" -1 -f "$work/all.sql" >/dev/null
psql -v ON_ERROR_STOP=1 "$target" -f "$work/test_invariants.sql" 2>&1 \
  | sed -n 's/^.*NOTICE:  //p; /passed/p; /FAIL/p; /ERROR/p'
