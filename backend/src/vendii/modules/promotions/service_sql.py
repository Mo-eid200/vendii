"""SQL shared by the search indexer and the listing page (no imports, so both can use it)."""

# Active boosts of one listing, shaped for the search card and the listing page.
PROMO_JSON_SQL = """
SELECT jsonb_build_object(
  'tier', (SELECT jsonb_build_object('key', p.key, 'level', b.level, 'tone', p.tone, 'text', p.ribbon_i18n,
                                     'until', upper(b.period))
             FROM ads.boosts b JOIN ads.products p ON p.key = b.product_key
            WHERE b.listing_id = CAST(:id AS uuid) AND b.kind = 'tier' AND b.status = 'active' AND b.period @> now()
            ORDER BY b.level DESC, upper(b.period) DESC LIMIT 1),
  'ribbons', coalesce((SELECT jsonb_agg(jsonb_build_object('key', p.key, 'tone', p.tone, 'text', p.ribbon_i18n)
                                        ORDER BY p.sort_order)
                         FROM ads.boosts b JOIN ads.products p ON p.key = b.product_key
                        WHERE b.listing_id = CAST(:id AS uuid) AND b.kind = 'ribbon' AND b.status = 'active'
                          AND b.period @> now()), '[]'::jsonb),
  'flash', (SELECT b.options || jsonb_build_object('until', upper(b.period))
              FROM ads.boosts b
             WHERE b.listing_id = CAST(:id AS uuid) AND b.kind = 'flash' AND b.status = 'active' AND b.period @> now()
             ORDER BY upper(b.period) DESC LIMIT 1)
) AS v
"""
