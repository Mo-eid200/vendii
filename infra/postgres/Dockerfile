# PostgreSQL 16 + PostGIS 3.4 + pgvector — matches what migration 0001 needs (Neon offers the same set).
FROM postgis/postgis:16-3.4
ARG PGVECTOR_VERSION=v0.8.0
RUN apt-get update \
 && apt-get install -y --no-install-recommends build-essential git postgresql-server-dev-16 ca-certificates \
 && git clone --depth 1 --branch ${PGVECTOR_VERSION} https://github.com/pgvector/pgvector.git /tmp/pgvector \
 && make -C /tmp/pgvector OPTFLAGS="" && make -C /tmp/pgvector install \
 && rm -rf /tmp/pgvector \
 && apt-get purge -y build-essential git postgresql-server-dev-16 && apt-get autoremove -y \
 && rm -rf /var/lib/apt/lists/*
