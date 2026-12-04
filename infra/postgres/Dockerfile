# PostgreSQL 16 + pgvector + PostGIS 3 — the same extension set Neon offers in production.
# Starts from the official pgvector image (Debian, current) and adds PostGIS from the PostgreSQL apt
# repository that the official postgres images already configure. No compiling, so the build is quick.
FROM pgvector/pgvector:pg16
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-16-postgis-3 postgresql-16-postgis-3-scripts \
 && rm -rf /var/lib/apt/lists/*
