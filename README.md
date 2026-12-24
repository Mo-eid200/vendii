<div align="center">

# VENDII

**The trust-first marketplace for homes and vehicles.**
Search by asking. Sell by pasting a link. Know who you are dealing with.

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-modular%20monolith-009688?logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-strict-3178C6?logo=typescript&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16%20%2B%20PostGIS-4169E1?logo=postgresql&logoColor=white)
![Redis](https://img.shields.io/badge/Redis-Streams-DC382D?logo=redis&logoColor=white)
![Tests](https://img.shields.io/badge/tests-238%20passing-13896B)
![License](https://img.shields.io/badge/license-proprietary-182033)

Designed and developed by **[OpenQCore AI](#about-openqcore-ai)**

[Overview](#overview) ·
[Features](#features) ·
[Architecture](#architecture) ·
[Quick start](#quick-start) ·
[Configuration](#configuration) ·
[Testing](#testing) ·
[Deployment](#deployment)

</div>

---

## Overview

VENDII is a multi-country marketplace for **real estate** and **vehicles**, launching first in
Albania. It is built around three ideas:

1. **Finding should feel like asking.** Buyers type or *say* what they want — in Albanian, English,
   Italian or Arabic — and get filters they can see and edit.
2. **Selling should take a minute.** Sellers bring an ad they already published elsewhere by pasting
   its link; the draft fills itself and a coach shows what is still missing.
3. **Trust should be visible.** Every seller has a profile, a trust score built from real behaviour,
   and badges that explain themselves. Prices are shown in the context of the market.

The whole platform — categories, fields, homepage, countries, prices, staff and permissions — is
run from an **Owner Dashboard**, without code releases.

## Features

### For buyers
| | |
|---|---|
| **Voice & natural-language search** | "2+1 në Bllok deri 150 mijë", "BMW X5 diesel after 2018", or the same request spoken in Egyptian Arabic — Arabic-Indic digits, thousands/millions words and spoken ranges included. Voice runs in the browser; a server fallback covers the rest. |
| **Living listing cards** | Photos rotate on their own only while the card is on screen, pause on hover, and never move for reduced-motion users. |
| **Complete listing pages** | Photo viewer, grouped specifications, map of the approximate area (or a car's inspection place), price check against comparable listings, mortgage calculator, similar listings, share to WhatsApp, view count, report. |
| **Map search** | Switch any result set to a map. |
| **Saved searches & favourites** | Instant, daily or weekly alerts. |

### For sellers, brokers and businesses
| | |
|---|---|
| **Import from another site** | Paste a link (MerrJep or any listing page) or the ad's text, from the first screen or from inside the form. Title, price, specs, location and every gallery photo are read (structured data, the page's own label/value pairs, a MerrJep reader, a seven-language label dictionary) and matched onto the category form; OpenQCore AI fills what's left, only with a quote from the ad. The preview shows where each value came from; unmatched fields stay empty for the seller. |
| **Listing coach** | Live quality score, missing fields in the order buyers care about, suggested title and description, photo checklist, and where the price sits in the market. |
| **Public profiles** | A photo for every person; a logo, cover, opening hours ("open now"), address with map, licence and team size for agencies, dealerships, developers and stores. A directory of professionals per country. |
| **Plans and allowances** | Listing, chat and offers are free. Each month a plan includes a number of agent negotiations (one per negotiation an agent runs, however many rounds) and AI credits (AI-written assistant replies, message translations). When one runs out nothing breaks: the person negotiates by hand, the assistant answers from its rules. Plans are monthly passes, never charged automatically. |
| **Team workspace (Q-pip)** | Businesses get a team chat inside VENDII: colleagues and customers, WhatsApp and Telegram, calls with live translation. People sign in with their VENDII account (SSO); whoever leaves the business is signed out at once; its messages ring the VENDII bell. Runs on [Q-pip](https://github.com/Mo-eid200/Q-PIP) through its integration API. |
| **Seller dashboard** | KPIs and 30-day views, items needing attention, per-listing statistics and coaching, profile editor with image upload, verification centre, security and privacy controls. |

### Trust & safety
- **Verification** — phone codes over **WhatsApp**, email codes via **Resend**, ID / business / broker-licence review by staff.
- **Trust score (0–100) and nine explainable badges**, recomputed from verification, history, reviews, response behaviour and confirmed reports.
- **Reused-photo and duplicate detection** on every upload and new listing.
- **Contact on request** — phone numbers never appear in page source; reveals are signed-in, rate-limited and logged.
- **Reports → cases** with automatic pausing past a threshold.

### For the owner and staff
- **Owner Dashboard** with 67 editable sections: catalog, places, languages and every site text, users, listings, moderation, deals, finance, promotions, homepage, settings, feature switches, staff, audit log.
- **Country launch wizard** — add a country, copy setup from a live one (prices converted at today's rate), go live once the readiness checklist is green.
- **Staff security** — live per-area permissions, per-country scope, mandatory two-step sign-in (TOTP + recovery codes), append-only audit trail.

### Platform
- Four languages with full **RTL** support for Arabic; per-country currency, phone format and units.
- **Privacy by design** — data export and account deletion (GDPR art. 15/17/20).
- Installable **PWA**.

## Architecture

```mermaid
flowchart LR
  subgraph Client
    W[Next.js 15 web app<br/>SSR + client islands]
  end
  subgraph API["FastAPI — modular monolith"]
    direction TB
    M1[identity · profiles · trust]
    M2[catalog · listing · media]
    M3[search · ai · messaging]
    M4[deal · negotiation · notify]
    M5[admin · geo · site]
  end
  W -- REST + WebSocket --> API
  API -- one transaction:<br/>write + outbox event --> PG[(PostgreSQL 16<br/>PostGIS · pgvector)]
  PG -- outbox relay --> RS[[Redis Streams]]
  RS --> WK[Workers<br/>search indexer · trust · duplicates<br/>media pipeline · importer · notifier]
  WK --> PG
  API -- presigned PUT --> S3[(Object storage<br/>R2 / MinIO)]
  WK --> S3
  WK -- email --> RE[Resend]
  WK -- codes --> WA[WhatsApp Cloud API]
```

**Key decisions**

- **Modular monolith** — one Python module per Postgres schema; modules talk through services and events, never each other's tables.
- **Transactional outbox** — every write and its event commit together; Redis Streams consumer groups keep the search index, trust scores, notifications and media in sync.
- **Categories are data** — attributes and options compile into versioned JSON Schema (2020-12); a new category or field ships from the dashboard.
- **Rules live in the database** — append-only audit and ledger, balanced journals, no double bookings, history triggers, enforced by constraints and tested.
- **SQL-first migrations** — plain `.sql` files, wrapped by Alembic.

Full write-up: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) · decisions: [`docs/adr/`](docs/adr/).

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy Core (async, asyncpg), Pydantic v2, Argon2id, JWT + rotating refresh tokens |
| Data | PostgreSQL 16 + PostGIS + pgvector (Neon in production), Redis 7 (Streams, rate limits, caches) |
| Frontend | Next.js 15 (App Router), React 19, TypeScript (strict), Tailwind CSS v4, TanStack Query, next-intl, MapLibre GL + OpenFreeMap |
| Media | S3-compatible storage (Cloudflare R2 / MinIO), Pillow pipeline (WebP variants, EXIF strip, perceptual hashes) |
| Messaging | Resend (email), WhatsApp Cloud API (authentication templates), WebSocket |
| Tooling | Docker Compose, Alembic, pytest, mypy, ruff, GitHub Actions |

## Repository structure

```
vendii/
├── backend/
│   ├── migrations/sql/          0001 foundation … 0007 profiles (plain SQL, forward-only)
│   ├── src/vendii/
│   │   ├── core/                config, db, security, money, ids, outbox, errors, country, phone
│   │   ├── modules/             identity · profiles · trust · geo · catalog · media · listing
│   │   │                        search · ai · messaging · negotiation · deal · notify · site · admin
│   │   └── workers/             outbox relay, stream consumers, periodic jobs
│   └── tests/                   unit, SQL-on-Postgres, integration, database invariants
├── frontend/
│   ├── messages/                sq · en · it · ar
│   └── src/
│       ├── app/[locale]/        home, search, listing, profiles, pros, sell, account, admin, login
│       ├── components/          cards, search, map, gallery, trust, account, sell, admin
│       └── lib/                 API client, auth, formatting, media upload, types
├── infra/                       Postgres image with extensions, MinIO init
├── docs/                        architecture and decision records
├── docker-compose.yml           the full stack locally
└── Makefile                     shortcuts (Linux/macOS/WSL)
```

## Quick start

**Requirements:** [Docker Desktop](https://www.docker.com/products/docker-desktop/) (running) and [Git](https://git-scm.com/).

```bash
git clone https://github.com/<your-account>/vendii.git
cd vendii
cp .env.example backend/.env          # Windows PowerShell: copy .env.example backend\.env
docker compose up --build             # or: make up
```

The first run builds images, applies migrations, publishes category schemas and loads demo data
(5–15 minutes depending on your connection).

| Service | URL |
|---|---|
| Web app | http://localhost:3000 |
| Owner Dashboard | http://localhost:3000/en/admin |
| API & interactive docs | http://localhost:8000/docs |
| Local inbox (emails, codes) | http://localhost:8025 |
| Object storage console | http://localhost:9001 |

**Demo accounts** (password `vendii-demo-2026`): `ana@demo.vendii` (property seller),
`marco@demo.vendii` (car seller), `admin@demo.vendii` (owner). In development, login codes are also
printed in the API logs (`docker compose logs -f api`).

<details>
<summary><b>Running the apps without Docker (for development)</b></summary>

```bash
# infrastructure only
docker compose up -d postgres redis minio mailpit

# backend
cd backend
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
vendii migrate && vendii catalog publish --all && vendii dev seed
uvicorn vendii.main:app --reload                  # API on :8000
vendii worker                                     # in a second terminal

# frontend
cd frontend
npm install
npm run dev                                       # web on :3000
```
</details>

## Configuration

All backend settings are environment variables prefixed with `VENDII_`; the full list with
comments is in [`.env.example`](.env.example). The API **refuses to start in production** with
development secrets or insecure cookies.

| Area | Variables |
|---|---|
| Core | `VENDII_ENV`, `VENDII_DATABASE_URL`, `VENDII_REDIS_URL`, `VENDII_WEB_ORIGINS`, `VENDII_PUBLIC_WEB_URL` |
| Secrets | `VENDII_JWT_SECRET`, `VENDII_OTP_HMAC_KEY`, `VENDII_TRUST_HMAC_KEY`, `VENDII_NEGOTIATION_ENC_KEY`, `VENDII_MFA_ENC_KEY` |
| Storage | `VENDII_S3_ENDPOINT_URL`, `VENDII_S3_PUBLIC_URL`, `VENDII_S3_BUCKET`, `VENDII_S3_ACCESS_KEY_ID`, `VENDII_S3_SECRET_ACCESS_KEY` |
| Email | `VENDII_RESEND_API_KEY`, `VENDII_MAIL_FROM`, `VENDII_MAIL_REPLY_TO` |
| WhatsApp | `VENDII_WHATSAPP_TOKEN`, `VENDII_WHATSAPP_PHONE_NUMBER_ID`, `VENDII_WHATSAPP_OTP_TEMPLATE`, `VENDII_WHATSAPP_API_VERSION` |
| Voice & import | `VENDII_STT_URL`, `VENDII_STT_API_KEY`, `VENDII_STT_MODEL`, `VENDII_IMPORT_PROXY_URL` |
| Workspace & translation | `VENDII_QPIP_BASE_URL`, `VENDII_QPIP_PUBLIC_URL`, `VENDII_QPIP_PLATFORM_KEY`, `VENDII_QPIP_WEBHOOK_URL`, `VENDII_INTEGRATIONS_ENC_KEY` |
| AI | `VENDII_AI_BASE_URL`, `VENDII_AI_API_KEY`, `VENDII_AI_MODEL` |
| Web | `NEXT_PUBLIC_API_URL`, `NEXT_PUBLIC_MEDIA_URL`, `NEXT_PUBLIC_SITE_URL`, `NEXT_PUBLIC_MAP_STYLE_URL` |

Generate a secret:
```bash
python -c "import secrets,base64;print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"
```

## Testing

```bash
make test                 # backend tests + database invariants on the Docker database
make test-sql-vanilla     # invariants on any plain Postgres 16
make lint                 # ruff + mypy
```

**238 backend tests**, including:

- **Database invariants** — append-only audit log and ledger, balanced journals, no double booking, one open negotiation per buyer, history triggers, UUIDv7 ordering.
- **Catalog engine** — every seeded category compiles to valid JSON Schema; demo listings validate; dependent options (model ↔ make) are enforced.
- **Search** — generated SQL runs on real Postgres; typos, aliases, Albanian labels and filters; Arabic, Egyptian-dialect and spoken queries parse into the right filters.
- **Seller tools** — import extraction from JSON-LD, OpenGraph and pasted text; SSRF protection (private, loopback, link-local and metadata addresses refused); schema fitting; price-insight statistics.
- **Profiles & privacy** — photo/logo/cover variants, ownership and purpose of images, unique and reserved handles, business-type rules, directory, phone reveal, data export, account deletion.
- **Trust, notifications, countries** — trust scoring and badges, duplicate probability, TOTP, WhatsApp template payloads, email templates, FX conversion, country resolution, phone normalisation.
- **Owner Dashboard** — every field maps to a real column; list/get/create/update/delete SQL runs on Postgres; permissions, country scope and last-owner protection.

## Deployment

| Component | Recommended |
|---|---|
| Database | Neon (Postgres 16 + PostGIS + pgvector) — run `vendii migrate` from CI |
| API + workers | Two deployments of the backend image (`uvicorn` with 2+ workers, and `vendii worker`); both scale horizontally |
| Web | Vercel or any Node host (`npm run build && npm start`) |
| Objects | Cloudflare R2 with CORS allowing `PUT` from the web origin |
| Redis | Managed Redis 7 (Upstash, Redis Cloud) |

**Before going live**

- [ ] Verify the sending domain in **Resend** and set `VENDII_RESEND_API_KEY`.
- [ ] Create a WhatsApp **authentication** template `vendii_otp` (copy-code button) in each language you serve, and get it approved by Meta.
- [ ] Generate real secrets; set `VENDII_ENV=prod` and secure cookies.
- [ ] Route the importer through an egress proxy that blocks private ranges (`VENDII_IMPORT_PROXY_URL`).
- [ ] Replace `frontend/public/icon-*.png` with the final brand mark.
- [ ] Ask every staff member to enable two-step sign-in.

## Security

- Argon2id passwords, short-lived JWT access tokens, rotating refresh tokens with reuse detection, httpOnly cookies.
- Mandatory TOTP for staff; live permission checks on every dashboard request; per-country staff scope.
- Rate limits on sign-in, codes, search, imports, voice and contact reveals.
- SSRF-hardened importer; images re-encoded and stripped of metadata.
- Sensitive values (negotiation limits, MFA secrets) sealed with AES-GCM; never emitted to events.
- Every staff change in an append-only audit log with before/after values.

Found a vulnerability? Please report it privately to the OpenQCore AI team — do not open a public issue.

## Contributing

1. Branch from `main`: `feature/<short-name>` or `fix/<short-name>`.
2. Database changes go in a new numbered file in `backend/migrations/sql/` with a matching Alembic version — never edit an applied migration.
3. Run `make test` and `make lint` before pushing; CI runs the same checks.
4. Add translations for every new UI text in `frontend/messages/` (English is the fallback).
5. Open a pull request with a short description of what changed and why.

## About OpenQCore AI

VENDII is designed, engineered and maintained by **OpenQCore AI**.

## License

Copyright © 2026 OpenQCore AI. All rights reserved.
This repository is proprietary and confidential. No part of it may be copied, modified or
distributed without written permission from OpenQCore AI.
