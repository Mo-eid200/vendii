# VENDII

Trust-first marketplace for real estate and vehicles, launching in Albania (Phase 1).
Monorepo: **Python backend** (FastAPI, PostgreSQL 16 + PostGIS + pgvector, Redis) and
**TypeScript frontend** (Next.js 15, App Router, next-intl with Albanian / English / Italian / Arabic + RTL).

```
vendii/
├── backend/                 FastAPI modular monolith — one module per Postgres schema
│   ├── migrations/sql/      0001 foundation schema · 0002 seed · 0003 hardening · 0004 reference data
│   ├── src/vendii/
│   │   ├── core/            config, db, ids (UUIDv7), money, security, outbox, idempotency, errors
│   │   ├── modules/         identity · geo · catalog · media · listing · search · messaging
│   │   │                    negotiation · deal · notify · ai
│   │   └── workers/         outbox relay → Redis Streams → consumers + periodic jobs
│   └── tests/               unit tests, SQL-backed tests, database invariant tests
├── frontend/                Next.js app (server-rendered search & listing pages, client wizard & inbox)
├── infra/postgres/          Postgres 16 + PostGIS + pgvector image
├── docs/                    architecture and decision records
└── docker-compose.yml       the whole stack locally
```

## Run it

Requirements: Docker with Compose v2.

```bash
make up          # builds, migrates, publishes category schemas, seeds demo data
```

| What | Where |
|---|---|
| Web app | http://localhost:3000 |
| **Owner Dashboard** | http://localhost:3000/ar/admin (sign in as `admin@demo.vendii`) |
| API + interactive docs | http://localhost:8000/docs |
| Emails (OTP codes, notifications) | http://localhost:8025 |
| Object storage console | http://localhost:9001 (vendii / vendii-secret) |

Demo accounts (password `vendii-demo-2026`): `ana@demo.vendii` (real estate seller),
`marco@demo.vendii` (car seller), `admin@demo.vendii` (staff owner).
Phone sign-in works too: in dev, OTP codes are printed in the `api` logs (`make logs`).

## Owner Dashboard

Everything the platform runs on is editable from `/admin` — 67 sections in 16 groups, each with
search, filters, sorting, paging, create / edit / delete, bulk delete, CSV export and row actions:

| Group | What you control |
|---|---|
| Catalog | sectors, the category tree (add / move / rename sub-categories), attributes and their options, which attributes each category uses, transaction types, deal workflows, published schemas |
| Places | countries, currencies, exchange rates, the location tree, points of interest |
| Languages & text | languages, **every text on the website** per language, glossary, content translations |
| Users & accounts | users (suspend / restore / sign out everywhere), accounts, organisations, members, verifications (approve / reject), broker licences, delegations, blocks |
| Listings | all listings (approve / reject / take down / restore / re-index), photos, status and price history, saved searches |
| Messages · Trust & safety · Reviews | conversations, hide messages, reports → cases, risk, signals, duplicates, review criteria, reviews |
| Deals · Bookings · Finance | deals, disputes, bookings, calendar blocks, nightly rates, payments, chart of accounts, ledger, commission rules, plans, subscriptions |
| Promotions & ads | packages, prices, placements, campaigns (approve / reject) |
| Website | **homepage sections** (order, titles, rails, banners), platform settings, feature switches |
| Team · AI · System | staff roles and members, AI prompts and usage, audit log, event queue (retry) |

Changes reach the site without a deploy: catalog edits re-publish the seller forms and search
filters immediately, homepage sections and site texts are read live, feature switches hide or show
features, and settings (listing expiry, review threshold, negotiation rounds) are read by the services.

Safety rails: permissions per area (`catalog.write`, `listings.read`, …) with ready-made roles
(owner, admin, moderator, support, finance, content, viewer); every change is written to the
append-only audit log with before/after values; records other data depend on are deactivated
instead of deleted; nobody can suspend themselves, remove the last owner, or grant owner rights
without being an owner.

## Test it

```bash
make test               # backend tests + database invariants against the docker database
make test-sql-vanilla   # invariants on any plain Postgres 16 (PostGIS/pgvector shimmed)
make lint
```

What the tests pin down (190 backend tests):

- **Database invariants** (`backend/tests/sql/test_invariants.sql`, 26 checks): append-only audit log
  and ledger, every ledger journal balances at commit, no double booking (exclusion constraint),
  one open negotiation per buyer per listing, a phone can be verified by only one user,
  reservation prices can never enter the event outbox, status/price history written by triggers
  with the request's actor, UUIDv7 ordering.
- **Catalog engine**: every seeded category compiles to a JSON Schema 2020-12 document; the demo
  listings validate against them; a car model must belong to its make; overrides narrow options.
- **Search**: the generated SQL runs on real Postgres for every sort mode; an indexed listing is
  found by title, typo ("appartament"), alias ("Bllok"), Albanian option label, and filters — and
  not by wrong filters.
- **Negotiation agent**: offers never cross the reservation price, never go backwards, reach a deal
  when zones overlap, walk away when they do not; the decision type cannot carry the reservation.
- **Owner Dashboard**: all 621 dashboard fields match real columns and types; every section's
  list / count / get / lookup SQL runs on Postgres; the real service code (via a psql-backed test
  harness) creates and renames categories with subtree moves, re-publishes forms after an option is
  added, refuses deleting in-use records, suspends users and revokes their sessions, protects the
  last owner, enforces per-area permissions, approves and takes down listings with notifications
  and audit entries, and neutralises spreadsheet formulas in CSV exports.
- **Workflows**: every seeded deal workflow is valid (no unreachable states, no ambiguous events);
  guards and roles are enforced.

## What buyers and sellers get

- **Home page**: voice or text search ("عاوز شقة 3 غرف في بلوكو من 400 لـ 700 يورو" works as well as
  "2+1 në Bllok deri 150 mijë"), then Homes and Vehicles rails whose cards rotate through each listing's
  photos (only while on screen, never for reduced-motion users).
- **Listing page**: photo viewer, grouped specifications, map of the approximate area (or the car's
  inspection place), price check against similar listings, mortgage calculator, seller card with trust
  score and badges, phone/WhatsApp revealed on request, share, report, view count, similar listings.
- **Profiles** (`/u/<handle>`): every person has a photo; agencies, dealerships, developers and stores
  have a logo, cover, opening hours ("open now"), address with map, licence, team size and all listings.
  `/pros` is the directory of professionals for the current country.
- **Seller dashboard** (`/account`): KPIs and 30-day views, what needs attention, listings with per-listing
  stats and coaching, public-profile editor (photo/logo/cover upload), WhatsApp and email verification,
  saved searches and favourites, two-step sign-in, data export and account deletion.
- **Import**: paste the link (or text) of an ad you already published elsewhere; the draft is filled
  from that one page, photos are copied through the normal pipeline, and only missing fields are asked for.
- **Listing coach**: live quality score, missing fields in the order buyers care about, title and
  description suggestions, photo checklist, price range of comparables.
- **Countries**: add one in Dashboard → Countries, copy setup from a live country (prices converted at
  today's rate), and go live once the checklist is green. Visitors switch country from the header.

## How it fits together

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). In one paragraph: every write happens in one
Postgres transaction that also inserts an outbox event; a relay publishes events to a Redis
Stream; consumer groups update the search read model, match saved searches, notify users over
WebSocket, run the negotiation agent, and process images. Categories, attributes and deal
workflows are **data**, compiled into versioned schemas, so a new category or attribute ships from
the Owner Dashboard without a code release.

## Going to production

- Database: Neon (Postgres 16 with PostGIS + pgvector) — run `vendii migrate` from CI.
- Objects: Cloudflare R2. Configure bucket CORS to allow `PUT` from the web origin (browsers upload directly).
- Set real secrets (see `.env.example`). The API **refuses to start** in `prod` with development
  secrets or non-secure cookies.
- Email goes through **Resend**: verify the sending domain, then set `VENDII_RESEND_API_KEY`.
- Phone codes go over **WhatsApp Cloud API**: create an *authentication* template named `vendii_otp`
  (copy-code button) in each language you serve, then set `VENDII_WHATSAPP_TOKEN` and `VENDII_WHATSAPP_PHONE_NUMBER_ID`.
- Staff must turn on two-step sign-in (TOTP) before the dashboard opens (`admin.require_mfa`).
- Voice search runs in the browser; for Firefox and in-app browsers set `VENDII_STT_URL` (any
  OpenAI-compatible transcription endpoint).
- Route the listing importer through an egress proxy that refuses private ranges (`VENDII_IMPORT_PROXY_URL`).
- PWA icons live in `frontend/public/icon-*.png`; replace them with the final brand mark.
- Run `api` (uvicorn, 2+ workers) and `worker` (`vendii worker`) as separate deployments; both scale horizontally.
