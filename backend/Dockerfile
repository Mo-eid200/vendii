FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libpq5 ffmpeg && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
COPY src ./src
RUN pip install -e ".[dev]"
COPY alembic.ini ./
COPY migrations ./migrations
COPY tests ./tests
RUN useradd --system --uid 10001 vendii && chown -R vendii /app
USER vendii
EXPOSE 8000
CMD ["sh", "-c", "uvicorn vendii.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --workers 2"]