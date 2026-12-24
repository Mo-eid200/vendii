# Architecture

## Shape: modular monolith

One deployable backend, split into modules that map 1:1 to Postgres schemas (`identity`,
`catalog`, `listing`, `search`, …). A module writes only its own schema. Reads across modules go
through the owning module's service or a read model. This keeps the speed of one codebase and one
database transaction while leaving clean seams to split a module out later.

| Module | Owns | Key ideas |
|---|---|---|
| identity | users, accounts, orgs, sessions, OTP, delegations | account = marketplace actor (person or organisation); refresh-token rotation with reuse detection; phone OTP sign-in |
| geo | countries, location tree, POIs | ltree paths (`al.tirana.tirana.blloku`), aliases for what people type |
| catalog | sectors, categories, attributes, workflows | **Dynamic Category Engine**: rows compile to immutable, versioned JSON Schema + UI schema |
| media | assets, variants | presigned direct upload; worker strips EXIF, makes WebP variants, perceptual hashes |
| listing | listings and their projections | lifecycle state machine; deterministic location fuzzing; quality score |
| search | read model, saved searches | one denormalised document per listing; FTS over all languages + trigram typo tolerance |
| messaging | conversations, messages | idempotent sends (client ids), risk flags (off-platform payment, phishing) |
| negotiation | negotiations, mandates, offers | AI agent negotiates inside a sealed reservation price |
| deal | deals, agreements, documents | workflow engine runs the data-defined state machine |
| notify | notifications | rendered client-side from keys → each user reads it in their language |

## Write path

```
HTTP request
  └─ db.transaction(ctx)                 SET LOCAL vendii.actor_* (triggers attribute history)
       ├─ state change
       ├─ core.outbox_events INSERT      same transaction → event exists iff change committed
       └─ COMMIT ──► NOTIFY vendii_outbox
relay (worker) ──► XADD vendii:events (Redis Stream)
consumer groups: search-indexer · saved-search-matcher · notifier · negotiation-agent · media-processor
```

Delivery is at-least-once; handlers are idempotent. Failures retry, then go to `vendii:events:dead`.

## Rules the database enforces (migration 0003)

Application bugs cannot break these:

- `core.audit_log`, `payment.ledger_entries`, `deal.agreement_signatures`, `deal.state_history`: append-only.
- Every ledger journal balances per currency (deferred constraint trigger, checked at COMMIT).
- Published category schemas are immutable; listings reference the version they were validated against.
- Listing status and price history are written by trigger, attributed to the request's actor.
- A live listing always has a location and a publish time.
- The outbox rejects payloads containing reservation prices.
- Booking calendar: no overlapping active blocks (exclusion constraint); expired holds are released.

## Dynamic Category Engine

```
catalog.categories (tree) + category_attributes (inherited down the tree, overridable)
  + attribute_definitions + attribute_options (dependent: model → make)
  + category_transaction_types (sale / rent_long / rent_short → workflow)
        │  vendii catalog publish   (modules/catalog/compiler.py, pure + deterministic)
        ▼
catalog.category_schemas(version):
  json_schema  — Draft 2020-12, one $def per transaction type, if/then for dependent enums
  ui_schema    — form groups, filters, card fields, searchable fields
```

The same compiled document drives server validation, the seller's form (`DynamicForm`), and
search filters (`SearchFilters`). Filters run against typed projections
(`listing.attr_numeric`, `listing.attr_option`) so range and facet queries use indexes.

## Security posture

- Access tokens: 15 min JWT (HS256, audience + issuer checked, `alg=none` rejected), held in memory
  by the web app. Refresh tokens: opaque, hashed at rest, httpOnly cookie, rotated on every use;
  reuse of an old token revokes the whole session family.
- Passwords: Argon2id (OWASP parameters), transparent rehash; constant-ish time for unknown users.
- OTP: 6 digits, HMAC-bound to the challenge id, 5 attempts, 5-minute TTL, per-destination and per-IP limits.
- Identifiers used for fraud detection (phones, IPs, devices) are HMAC'd, never stored raw in the trust graph.
- Reservation prices: AES-256-GCM with the mandate id as authenticated data; decrypted only inside
  `negotiation_agent`, never logged, never in events, never returned.
- Idempotency-Key on any mutating request; replays return the stored response.
- Rate limits (Redis sliding window) on sign-in, OTP, listing creation, messages, search.
- Exact listing coordinates are never exposed; the public point is a stable offset per listing.

## Scaling notes

- Postgres search handles Phase 1 comfortably (GIN FTS + trigram, GiST geo, keyset pagination).
  `search.listing_documents` is already the document shape for OpenSearch in Phase 2.
- `messaging.messages` is the first table to partition (by month) past ~50M rows.
- API and worker are stateless; scale them independently. Periodic jobs take an advisory lock so
  only one worker runs each.

## Owner Dashboard

```
registry.py   67 resources → table, fields (kind, required, readonly, create_only, ref, options…),
              permission area, soft-delete rule, row actions
model.py      strict input coercion per kind; unknown/read-only fields are errors, not ignored
sqlgen.py     list / get / insert / update / delete / lookup SQL — quoted identifiers, bound values
hooks.py      business rules around generic writes: tree paths + subtree moves, workflow validation,
              last-owner guard, session revocation on suspend, org → account, timestamps;
              row actions (approve, reject, suspend, publish, retry, open case, …)
service.py    permission check → coerce → before-hook → SQL → after-hook → audit, one transaction;
              catalog edits then re-publish schemas (per-category savepoints, errors reported)
```

The frontend renders every section from `/v1/admin/meta` (fields, labels in en/ar/sq, permissions),
so a new table in the registry appears in the dashboard with no UI code. Purpose-built screens sit
on top for the jobs done daily: overview KPIs, the moderation queue, and the category tree with a
live preview of the seller form.

Public endpoints that close the loop to the website: `/v1/site/config` (flags, public settings,
languages), `/v1/site/homepage` (sections with their listings resolved), `/v1/i18n/{locale}/strings`
(text overrides, merged into the site's messages every 60 s).

## Countries

Every request resolves a country: `?country=` → `X-Country` header (the web sets it from the
`vendii_country` cookie) → the default. Only countries with `launch_status = 'live'` and `is_active`
are selectable. Listings belong to the country of their location; search, homepage sections,
categories/sectors, phone normalisation (prefix + trunk), commission rules, promotion prices and staff
scope all read it. `admin/countries.py` computes a readiness checklist and copies setup from a live
country (amounts converted with the latest `geo.fx_rates`, refreshed every 6 hours).

## Trust

`trust/engine.py` is a pure function from facts (verification, age, deals, reviews, response
behaviour, confirmed reports, reused photos) to a 0–100 score, components and badges. The
trust-updater consumer recomputes on relevant events; a periodic job sweeps recent accounts. Each badge
has a one-line explanation in the UI. Reports open a case after a configurable threshold; the
duplicate-detector scores new listings against nearby ones (photos, position, price, attributes, title).

## Profiles

Profile data lives on `identity.accounts` (who sells), not on users (who logs in). People get a
round photo (`purpose=avatar`, centre-cropped squares); organisations get a logo (`purpose=logo`,
padded transparent squares) and a cover (`purpose=cover`, 3:1). `seller_type` is chosen by individuals
(private/broker) and derived by trigger from `organizations.kind` for businesses. Phone numbers are
never part of a profile payload: `POST /v1/profiles/{handle}/reveal` is signed-in, rate limited and
logged. `profiles.service.cards()` is the one place that renders "who is this" for other modules.

## Listing import and the listing coach

`listing/importer.py` fetches exactly one page with an SSRF-hardened client (http/https, default
ports, every hop's DNS answer must be public, manual redirects ≤ 3, 3 MB cap) and extracts JSON-LD,
OpenGraph and free text (Albanian/English/Italian/Arabic patterns). `listing/assistant.py` fits the
result to the category's compiled schema (option matching by value or any label), lists missing
required/recommended fields by buyer importance, writes a title/description draft and review tips.
Photos are queued (`media.import_requested`) and copied by the media-importer worker, then go
through the normal media pipeline, so reused or stolen photos are still detected. The seller must
attest the ad is theirs; the source URL is stored on the listing.

Reading a page goes in layers, highest trust first:

1. **Layout.** The page reader keeps each piece of text with its block, heading and link, so it can
   read what a person sees: the page's own "label: value" pairs (spec tables, `<dl>`, chips), the
   price printed under the title (with "/ month" read as a rent period), the description block (the
   one that starts like the page's summary, else the first real paragraph under the title), the
   breadcrumb above the title, and full-size photos kept in gallery links and `data-*` attributes.
   Phone numbers, emails and links are taken out of the description (buyers use VENDII's contact
   options).
2. **Site readers** (`listing/import_sites.py`). One platform's own habits, pure and unit-tested.
   The MerrJep family (merrjep.al, merrjep.com, pazar3.mk/.me, mojtrg.rs) has no structured data:
   its reader takes the spec chips under the price, the prose between the chips and the shop box,
   and only the gallery photos (their files are named after the ad, so thumbnails of other ads are
   left out), at original size.
3. **Dictionary** (`listing/import_map.py`). Labels and values in Albanian, English, Italian, Arabic,
   German, French and Serbian/Macedonian → VENDII keys ("Kilometrazha: 180 000 - 189 999" → 180000 km,
   "Karburanti: Nafte" → diesel, "Targa: Shqiptare" → customs cleared, "Numri i dhomave: 2" → 1
   bedroom, "Lloji i njoftimit: Jepet me qera" → long rent; "Kërkohet" flags a wanted ad). Category
   comes from the breadcrumb, then the title, checked against the live catalog.
4. **AI** (OpenQCore, `ai.llm.chat_json`). Picks the category when the words didn't, then fills only
   the fields still empty, only with option values the form allows, and only when it can quote the
   ad (no quote found in the ad, no value). Off, slow or failing → the rules' result stands.

Everything is fitted to the category form again at the end. The preview returns, per field, where
the value came from (`page`, `text` or `ai`) and what the other site called it, plus the page's
pairs that weren't used. Nothing is saved: the seller reviews, picks photos and a cover, and the
result opens as a draft in the normal form (from the first screen, or from "Import from a link"
inside the form, which fills only empty fields).

**Sites that refuse servers.** Bot protection (Cloudflare and the like) often blocks datacenter
addresses but shows the ad to the person who posted it. A refusal (401/403/429/503, or a block or
challenge page instead of the ad, `importer.looks_blocked`) is reported as `import_site_blocked`,
and the web app offers the seller's own browser instead:

- **The VENDII button** (`frontend/src/lib/importCapture.ts`), a bookmarklet. On the ad's page it
  copies the page as shown (scripts and styles removed, JSON-LD kept, each image's real address kept
  in `data-vendii-src`), opens `/{locale}/sell?import=capture`, and hands the page over with
  `postMessage` once that window says it's ready (it only answers VENDII's origin and that window).
  It also leaves the page on the clipboard, for sites that cut the link between the windows. When the
  seller imports, VENDII asks it for the kept photos; it fetches them in the browser (no cookies) and
  they are uploaded like any photo. Photos it can't fetch are copied by the worker as before.
- **A saved page** (Ctrl+S, HTML only) uploaded as a file; its address comes from the canonical link,
  `og:url` or the browser's "saved from" note, or the seller pastes it.

Either way the preview endpoint receives `html` with the `url`: the page is parsed with the same
readers and mapping, never fetched; ownership confirmation, rate limits and the draft-only flow are
unchanged, and a captured block page is refused (`import_capture_blocked`).

## Voice and natural-language search

Browsers with the Web Speech API transcribe locally and call `/v1/search/parse`; others record a
short clip for `/v1/search/voice` (OpenAI-compatible STT, nothing stored). `ai/query_parser.normalize_spoken`
turns spoken/Arabic phrasing (Egyptian dialect included, Arabic-Indic digits, "ألف/مليون", ranges like
"من 400 لـ 700", "between", "nga … deri") into the canonical forms the rule parser understands.
