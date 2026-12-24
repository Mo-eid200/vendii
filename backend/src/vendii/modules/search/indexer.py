"""Builds search.listing_documents from listing.* events (run by the search-indexer consumer).

One statement per listing: public listings are upserted, everything else is removed. The text
vector covers the title and description in every locale we have, the category and location
names in every language, and the labels of searchable attribute options — so "apartament",
"appartamento" and "شقة" all find the same flat.
"""

from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from vendii.modules.promotions.service_sql import PROMO_JSON_SQL

if TYPE_CHECKING:  # keeps UPSERT importable (and testable) without the DB driver stack
    from sqlalchemy.ext.asyncio import AsyncConnection

UPSERT_TEMPLATE = """
WITH l AS (
  SELECT l.*, c.path AS category_path, c.name_i18n AS category_name, loc.path AS location_path,
         loc.name_i18n AS location_name
    FROM listing.listings l
    JOIN catalog.categories c ON c.id = l.category_id
    LEFT JOIN geo.locations loc ON loc.id = l.location_id
   WHERE l.id = :id AND l.deleted_at IS NULL AND l.status IN ('active', 'reserved', 'under_offer')
),
tr AS (
  SELECT string_agg(t.text, ' ') AS text, array_agg(DISTINCT t.locale) AS locales
    FROM i18n.content_translations t
   WHERE t.entity_type = 'listing' AND t.entity_id = :id AND t.status = 'active'
),
opt_labels AS (
  SELECT string_agg(lbl.value, ' ') AS text
    FROM listing.attr_option ao
    JOIN catalog.attribute_options o ON o.attribute_id = ao.attribute_id AND o.value_key = ao.option_key
    CROSS JOIN LATERAL jsonb_each_text(o.label_i18n) lbl
   WHERE ao.listing_id = :id
),
loc_names AS (
  -- every ancestor's names in every language, plus the spellings people type ("Bllok", "Tirona")
  SELECT string_agg(concat_ws(' ', n.names, array_to_string(anc.aliases, ' ')), ' ') AS text
    FROM l JOIN geo.locations anc ON anc.path @> l.location_path AND anc.country_code = l.country_code
    CROSS JOIN LATERAL (SELECT string_agg(value, ' ') AS names FROM jsonb_each_text(anc.name_i18n)) n
),
cover AS (
  SELECT v.storage_key, a.width, a.height
    FROM listing.listing_media lm
    JOIN media.assets a ON a.id = lm.asset_id
    LEFT JOIN media.variants v ON v.asset_id = a.id AND v.variant = 'card_640'
   WHERE lm.listing_id = :id AND a.kind = 'image'
   ORDER BY lm.is_cover DESC, lm.position LIMIT 1
),
promo AS (__PROMO__),
gallery AS (  -- up to 8 photos (a free plan's whole allowance) so cards can rotate through them
  SELECT jsonb_agg(jsonb_build_object('key', g.storage_key, 'w', g.width, 'h', g.height) ORDER BY g.ord) AS items
    FROM (SELECT v.storage_key, v.width, v.height, row_number() OVER (ORDER BY lm.is_cover DESC, lm.position) AS ord
            FROM listing.listing_media lm
            JOIN media.assets a ON a.id = lm.asset_id AND a.status = 'ready'
            JOIN media.variants v ON v.asset_id = a.id AND v.variant = 'card_640'
           WHERE lm.listing_id = :id ORDER BY lm.is_cover DESC, lm.position LIMIT 8) g
),
seller AS (
  SELECT a.id, a.display_name, a.kind, a.handle, a.seller_type, listing.seller_role(l.seller_type) AS role,
         t.score, coalesce(t.badges, '{}') AS badges,
         (SELECT v.storage_key FROM media.variants v
           WHERE v.asset_id = coalesce(o.logo_media_id, a.avatar_media_id) AND v.variant = 'square_96') AS avatar_key
    FROM l JOIN identity.accounts a ON a.id = l.account_id
    LEFT JOIN identity.organizations o ON o.id = a.organization_id
    LEFT JOIN trust.scores t ON t.account_id = a.id
),
body AS (
  SELECT concat_ws(' ', l.title, l.description, l.public_code, tr.text, opt_labels.text, loc_names.text,
                   (SELECT string_agg(value, ' ') FROM jsonb_each_text(l.category_name))) AS text,
         tr.locales
    FROM l LEFT JOIN tr ON true LEFT JOIN opt_labels ON true LEFT JOIN loc_names ON true
)
INSERT INTO search.listing_documents AS d
  (listing_id, country_code, sector_key, category_path, transaction_type, location_path, public_point,
   price_eur_minor, price_period, status, tsv, search_text, locales, quality_score, trust_score,
   promotion_level, published_at, card, updated_at)
SELECT l.id, l.country_code, l.sector_key, l.category_path, l.transaction_type, l.location_path, l.public_point,
       l.price_eur_minor, l.price_period, l.status,
       setweight(to_tsvector('simple', core.immutable_unaccent(l.title)), 'A')
         || setweight(to_tsvector('simple', core.immutable_unaccent(coalesce(body.text, ''))), 'C'),
       core.immutable_unaccent(lower(concat_ws(' ', l.title, l.public_code, (SELECT text FROM loc_names)))),
       array_remove(array_append(coalesce(body.locales, '{}'), l.original_locale), NULL),
       l.quality_score, (SELECT score FROM seller), l.promotion_level, l.published_at,
       jsonb_build_object(
         'id', l.id, 'code', l.public_code, 'title', l.title, 'status', l.status,
         'category_path', l.category_path::text, 'category_name', l.category_name,
         'transaction_type', l.transaction_type,
         'price', jsonb_build_object('amount', l.price_amount, 'currency', l.price_currency,
                                     'period', l.price_period, 'negotiable', l.price_negotiable),
         'location', jsonb_build_object('path', l.location_path::text, 'name', l.location_name,
                                        'precision', l.location_precision),
         'cover', (SELECT jsonb_build_object('key', storage_key, 'w', width, 'h', height) FROM cover),
         'images', coalesce((SELECT items FROM gallery), '[]'::jsonb),
         'promo', (SELECT v FROM promo),
         'map', __MAP__,
         -- what anyone may see: fields the category marks private (x-pii, e.g. a VIN) stay off the public card
         'attributes', coalesce((
           SELECT jsonb_object_agg(a.key, a.value) FROM jsonb_each(l.attributes) a
            WHERE coalesce((SELECT cs.json_schema #> ARRAY['$defs', l.transaction_type, 'properties', a.key, 'x-pii']
                              FROM catalog.category_schemas cs
                             WHERE cs.category_id = l.category_id AND cs.version = l.schema_version),
                           'false'::jsonb) IN ('false'::jsonb, 'null'::jsonb)), '{}'::jsonb),
         'seller', (SELECT jsonb_build_object('id', id, 'name', display_name, 'kind', kind, 'handle', handle,
                                              'type', seller_type, 'role', role, 'trust', score,
                                              'badges', to_jsonb(badges),
                                              'avatar_key', avatar_key) FROM seller),
         'promotion_level', l.promotion_level, 'published_at', l.published_at,
         'summary', nullif(l.summary, ''),
         -- a price cut in the last 30 days since it went live, while that cut is still the price
         'price_drop', (SELECT jsonb_build_object('from', x.old_amount, 'at', x.changed_at)
                          FROM (SELECT ph.old_amount, ph.new_amount, ph.changed_at FROM listing.price_history ph
                                 WHERE ph.listing_id = l.id AND ph.currency = l.price_currency
                                   AND ph.changed_at > l.published_at ORDER BY ph.changed_at DESC LIMIT 1) x
                         WHERE x.changed_at > now() - interval '30 days' AND x.old_amount > x.new_amount
                           AND x.new_amount = l.price_amount),
         -- what the property shows beyond photos: a video tour, a 3D tour, floor plans (no key when nothing)
         'showcase', (SELECT nullif(jsonb_strip_nulls(jsonb_build_object(
                         'video', CASE WHEN sc.video_url IS NOT NULL OR EXISTS (
                                         SELECT 1 FROM listing.listing_media vm JOIN media.assets va ON va.id = vm.asset_id
                                          WHERE vm.listing_id = l.id AND va.kind = 'video' AND va.status = 'ready')
                                       THEN true END,
                         'tour', CASE WHEN sc.tour_url IS NOT NULL THEN true END,
                         'plans', (SELECT nullif(count(*), 0) FROM listing.floor_plans fp WHERE fp.listing_id = l.id))),
                       '{}'::jsonb)
                        FROM (SELECT 1) one LEFT JOIN listing.showcase sc ON sc.listing_id = l.id),
         -- staff checked the ownership papers or visited, and nothing they checked has changed since
         'verified', (SELECT true FROM listing.verifications lv WHERE lv.listing_id = l.id
                         AND lv.status = 'verified' AND lv.expires_at > now()),
         'views', (SELECT st.views FROM listing.stats st WHERE st.listing_id = l.id),
         -- a rental car whose every car is out right now: when the first one is free again
         'rented_until', (SELECT min(upper(cr.period)) FROM booking.car_rentals cr
                           WHERE cr.listing_id = l.id AND cr.status IN ('confirmed','active') AND cr.period @> now()
                          HAVING count(DISTINCT cr.unit) >= coalesce((SELECT t.fleet_size FROM booking.car_rental_terms t
                                                                       WHERE t.listing_id = l.id), 1)),
         -- a unit in a new-build project the developer has published
         'project', (SELECT jsonb_build_object('slug', pj.slug, 'name', pj.name, 'stage', pj.stage,
                                               'handover_on', pj.handover_on)
                       FROM listing.projects pj WHERE pj.id = l.project_id AND pj.status = 'published')
       ),
       now()
  FROM l LEFT JOIN body ON true
ON CONFLICT (listing_id) DO UPDATE SET
  country_code = EXCLUDED.country_code, sector_key = EXCLUDED.sector_key, category_path = EXCLUDED.category_path,
  transaction_type = EXCLUDED.transaction_type, location_path = EXCLUDED.location_path,
  public_point = EXCLUDED.public_point, price_eur_minor = EXCLUDED.price_eur_minor,
  price_period = EXCLUDED.price_period, status = EXCLUDED.status, tsv = EXCLUDED.tsv,
  search_text = EXCLUDED.search_text, locales = EXCLUDED.locales, quality_score = EXCLUDED.quality_score,
  trust_score = EXCLUDED.trust_score, promotion_level = EXCLUDED.promotion_level,
  published_at = EXCLUDED.published_at, card = EXCLUDED.card, updated_at = now()
RETURNING listing_id
"""

# Approximate map pin (public_point is already fuzzed per the seller's chosen precision).
MAP_POSTGIS = ("CASE WHEN l.public_point IS NULL THEN NULL ELSE jsonb_build_object("
               "'lat', round(ST_Y(l.public_point::geometry)::numeric, 5), 'lng', round(ST_X(l.public_point::geometry)::numeric, 5), "
               "'precision', l.location_precision) END")
# Active tier, ribbons and flash deal (same SQL the listing page uses).
UPSERT_TEMPLATE = UPSERT_TEMPLATE.replace("__PROMO__", PROMO_JSON_SQL.strip())
UPSERT = UPSERT_TEMPLATE.replace("__MAP__", MAP_POSTGIS)
UPSERT_VANILLA = UPSERT_TEMPLATE.replace("__MAP__", "NULL::jsonb")  # for PostgreSQL without PostGIS (tests)


async def reindex(conn: AsyncConnection, listing_id: uuid.UUID) -> bool:
    """Returns True if the listing is now searchable."""
    from vendii.core import db

    kept = await db.fetch_val(conn, UPSERT, {"id": listing_id})
    if kept is None:
        await db.execute(conn, "DELETE FROM search.listing_documents WHERE listing_id = :id", {"id": listing_id})
    group = await db.fetch_val(conn, "SELECT group_id FROM listing.listings WHERE id = :id", {"id": listing_id})
    if group is not None:
        await regroup(conn, group)
    return kept is not None


REGROUP = """
WITH g AS (
  SELECT d.listing_id,
         row_number() OVER (ORDER BY d.promotion_level DESC, d.published_at ASC NULLS LAST, d.listing_id) AS rn,
         count(*) OVER () AS n
    FROM search.listing_documents d JOIN listing.listings l ON l.id = d.listing_id
   WHERE l.group_id = :g AND d.status = 'active'
)
UPDATE search.listing_documents d
   SET group_lead = (g.rn = 1), card = jsonb_set(d.card, '{also}', to_jsonb(g.n - 1))
  FROM g WHERE d.listing_id = g.listing_id
"""


async def regroup(conn: AsyncConnection, group_id: uuid.UUID) -> None:
    """One listing of the group leads in search; its card counts the others ("also offered by N")."""
    from vendii.core import db

    await db.execute(conn, REGROUP, {"g": group_id})


async def reindex_all(conn: AsyncConnection) -> int:
    from vendii.core import db

    ids = await db.fetch_all(conn, "SELECT id FROM listing.listings WHERE status IN ('active','reserved','under_offer') "
                                   "AND deleted_at IS NULL")
    for r in ids:
        await reindex(conn, r["id"])
    await db.execute(conn, "DELETE FROM search.listing_documents d WHERE NOT EXISTS (SELECT 1 FROM listing.listings l "
                           "WHERE l.id = d.listing_id AND l.status IN ('active','reserved','under_offer') "
                           "AND l.deleted_at IS NULL)")
    return len(ids)
