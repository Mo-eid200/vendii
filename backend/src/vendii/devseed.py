"""Local demo data. Never run in prod (guarded)."""

from __future__ import annotations

import random
from typing import Any

from vendii.config import get_settings
from vendii.core import db, security
from vendii.core.ids import uuid7
from vendii.devseed_data import CARS, DEMO_PASSWORD, REAL_ESTATE
from vendii.modules.catalog.validation import project, validate_attributes
from vendii.modules.listing.domain import public_point
from vendii.modules.search.indexer import reindex


async def seed() -> None:
    settings = get_settings()
    if settings.is_prod:
        raise SystemExit("refusing to seed demo data in prod")
    db.init_engine(settings)
    async with db.transaction() as conn:
        accounts: dict[str, Any] = {}
        for email, name, phone in (("ana@demo.vendii", "Ana Hoxha", "+355690000101"),
                                   ("marco@demo.vendii", "Marco Rossi", "+355690000102"),
                                   ("admin@demo.vendii", "VENDII Admin", "+355690000100")):
            uid = await db.fetch_val(conn, "SELECT id FROM identity.users WHERE email = :e", {"e": email})
            if uid is None:
                uid = uuid7()
                await db.execute(conn, "INSERT INTO identity.users (id, email, email_verified_at, phone_e164, phone_verified_at, "
                                       "password_hash, locale, country_code) VALUES (:id, :e, now(), :p, now(), :h, 'en', 'AL')",
                                 {"id": uid, "e": email, "p": phone, "h": security.hash_password(DEMO_PASSWORD)})
                await db.execute(conn, "INSERT INTO identity.accounts (kind, user_id, display_name, country_code) "
                                       "VALUES ('individual', :u, :n, 'AL')", {"u": uid, "n": name})
            accounts[email] = await db.fetch_val(conn, "SELECT id FROM identity.accounts WHERE user_id = :u", {"u": uid})
            if email.startswith("admin"):
                await db.execute(conn, "INSERT INTO admin.staff_members (user_id, role_key) VALUES (:u, 'owner') "
                                       "ON CONFLICT DO NOTHING", {"u": uid})

        if await db.fetch_val(conn, "SELECT count(*) FROM listing.listings WHERE title = :t", {"t": REAL_ESTATE[0][0]}):
            print("demo data already present")
            return
        rnd = random.Random(7)  # noqa: S311 - deterministic demo coordinates
        jobs = [(accounts["ana@demo.vendii"], "real_estate.residential.apartments" if "studio" in t.lower() or "apart" in t.lower()
                 else ("real_estate.residential.villas" if "Villa" in t else "real_estate.residential.houses"),
                 t, loc, pt, tx, price, attrs) for t, loc, pt, tx, price, attrs in REAL_ESTATE]
        jobs += [(accounts["marco@demo.vendii"], cat, t, "al.tirana.tirana", (41.3275 + rnd.uniform(-.02, .02),
                  19.8187 + rnd.uniform(-.02, .02)), "sale", price, attrs) for cat, t, price, attrs in CARS]
        for account, cat_path, title, loc_path, (lat, lng), tx, price, attrs in jobs:
            cat = await db.fetch_one(conn, "SELECT id, sector_key, current_schema_version FROM catalog.categories "
                                           "WHERE path = CAST(:p AS ltree)", {"p": cat_path})
            assert cat is not None, f"category {cat_path} missing — run migrations first"
            schema = await db.fetch_one(conn, "SELECT json_schema FROM catalog.category_schemas WHERE category_id = :c "
                                              "AND version = :v", {"c": cat["id"], "v": cat["current_schema_version"]})
            if schema is None:
                raise SystemExit("run `vendii catalog publish` first")
            validate_attributes(schema["json_schema"], tx, attrs, draft=False)
            lid = uuid7()
            plat, plng = public_point(lid, lat, lng, "approximate")
            await db.execute(
                conn,
                "INSERT INTO listing.listings (id, account_id, created_by_user_id, seller_type, sector_key, category_id, "
                "transaction_type, schema_version, country_code, status, title, description, original_locale, "
                "price_amount, price_currency, price_period, price_eur_minor, location_id, point, public_point, "
                "location_precision, attributes, published_at, expires_at, quality_score) "
                "SELECT :id, :acc, a.user_id, 'owner', :sector, :cat, :tx, :sv, 'AL', 'active', :title, :desc, 'en', "
                ":price, 'EUR', :period, :price, l.id, ST_SetSRID(ST_MakePoint(:lng, :lat), 4326)::geography, "
                "ST_SetSRID(ST_MakePoint(:plng, :plat), 4326)::geography, 'approximate', CAST(:attrs AS jsonb), "
                "now() - make_interval(hours => :age), now() + interval '60 days', :q "
                "FROM identity.accounts a, geo.locations l WHERE a.id = :acc AND l.path = CAST(:loc AS ltree)",
                {"id": lid, "acc": account, "sector": cat["sector_key"], "cat": cat["id"], "tx": tx,
                 "sv": cat["current_schema_version"], "title": title,
                 "desc": f"{title}. Demo listing for local development — not a real offer.",
                 "price": price, "period": {"sale": "once", "rent_long": "month", "rent_short": "night"}[tx],
                 "lat": lat, "lng": lng, "plat": plat, "plng": plng, "attrs": db.jsonb(attrs),
                 "age": rnd.randint(1, 200), "loc": loc_path, "q": rnd.randint(55, 92)})
            await db.execute(conn, "INSERT INTO listing.stats (listing_id, views) VALUES (:id, :v)",
                             {"id": lid, "v": rnd.randint(10, 900)})
            proj = project(schema["json_schema"], tx, attrs)
            for key, value in proj.numeric:
                await db.execute(conn, "INSERT INTO listing.attr_numeric SELECT :l, id, :v FROM catalog.attribute_definitions "
                                       "WHERE key = :k", {"l": lid, "v": value, "k": key})
            for key, opt in proj.options:
                await db.execute(conn, "INSERT INTO listing.attr_option SELECT :l, id, :o FROM catalog.attribute_definitions "
                                       "WHERE key = :k", {"l": lid, "o": opt, "k": key})
            await reindex(conn, lid)
        print(f"seeded {len(jobs)} listings. Sign in as ana@demo.vendii / marco@demo.vendii / admin@demo.vendii "
              f"with password {DEMO_PASSWORD}")
    await db.dispose_engine()
