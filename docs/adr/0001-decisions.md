# Decision records (Phase 1)

## ADR-001 Modular monolith over microservices
A two-sided marketplace at launch changes shape weekly. One deployable with schema-per-module gives
real transactions across a change (listing + outbox + history), one migration pipeline, and the
option to extract a module later along an existing seam. Revisit when a module needs independent
scaling or a separate team owns it.

## ADR-002 SQL-first schema, Core queries instead of an ORM
The schema (116 tables, triggers, exclusion constraints, ltree, PostGIS) is authored in SQL and is
the source of truth. Repositories use SQLAlchemy Core `text()` with bound parameters. Mirroring the
schema in ORM classes would duplicate it and hide the SQL that matters for performance.

## ADR-003 Transactional outbox + Redis Streams
Events are written in the same transaction as the change and relayed to Redis Streams (consumer
groups, acknowledgements, claiming of stuck messages). Kafka is unnecessary at this scale; the outbox
table means switching brokers later changes only the relay.

## ADR-004 Categories and workflows are data
New verticals (electronics, jobs) and new attributes are configuration, compiled into immutable
versioned schemas. Listings record the schema version they were validated against, so changing a
category never invalidates existing listings.

## ADR-005 Search read model in Postgres for Phase 1
One denormalised row per public listing, rebuilt by a consumer. Attribute filters use the listing
module's typed projections (`listing.attr_numeric/attr_option`), the one sanctioned cross-module
read, because duplicating them would double write volume for no gain. Phase 2 pushes the same
document to OpenSearch behind the same API.

## ADR-006 Negotiation agent is deterministic
The agent's moves come from a time-dependent concession curve (Faratin et al.), not from an LLM. An
LLM may phrase messages, but it never sees the reservation price and cannot choose amounts. This
makes the agent auditable and its limits provable by tests.

## ADR-007 Albanian as the default locale
Albania launches first: `sq` is the default route locale, Albanian labels ship for every category
and attribute, and AL phone numbers normalise from local format (`069…`). Arabic is fully supported
with RTL via logical CSS properties.
