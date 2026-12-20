# HaorWatch API — Hugging Face Docker Space
# One container: PostgreSQL 16 + PostGIS, the U-Net bundle, and FastAPI on :7860.
# Pinned to bookworm so the PGDG PostgreSQL 16 repository below matches the base
# distribution (the floating `python:3.11-slim` tag moved to trixie).
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DEBIAN_FRONTEND=noninteractive \
    PGDATA=/data/pgdata \
    HF_HOME=/data/hf

# PostgreSQL 16 + PostGIS from the PGDG repository (matches the seed dump's
# server major version so pg_restore is version-compatible).
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates gnupg \
    && install -d /usr/share/postgresql-common/pgdg \
    && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
        -o /usr/share/postgresql-common/pgdg/apt.postgresql.org.asc \
    && echo "deb [signed-by=/usr/share/postgresql-common/pgdg/apt.postgresql.org.asc] https://apt.postgresql.org/pub/repos/apt bookworm-pgdg main" \
        > /etc/apt/sources.list.d/pgdg.list \
    && apt-get update && apt-get install -y --no-install-recommends \
        postgresql-16 postgresql-16-postgis-3 postgresql-client-16 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Hugging Face Spaces run containers as UID 1000.
RUN useradd -m -u 1000 appuser

COPY requirements.txt requirements-ml.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch>=2.6,<3.0"

COPY . .

RUN mkdir -p /data && chown -R appuser:appuser /app /data
USER appuser

EXPOSE 7860
CMD ["sh", "/app/start.sh"]
