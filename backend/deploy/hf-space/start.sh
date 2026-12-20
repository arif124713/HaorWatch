#!/bin/sh
# HaorWatch API container entrypoint: local PostGIS -> schema/data -> FastAPI.
set -e

SOCKET_DIR=/tmp/pgsock
PGBIN="$(ls -d /usr/lib/postgresql/*/bin | head -n 1)"
mkdir -p "$SOCKET_DIR" "$PGDATA"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
  echo "[start] initialising PostgreSQL data directory in $PGDATA"
  "$PGBIN/initdb" -D "$PGDATA" -U postgres --auth=trust --locale=C >/dev/null
fi

echo "[start] launching PostgreSQL"
"$PGBIN/pg_ctl" -D "$PGDATA" -l /tmp/postgres.log \
  -o "-p 5432 -k $SOCKET_DIR -c listen_addresses=''" start

for _ in $(seq 1 30); do
  if "$PGBIN/pg_isready" -h "$SOCKET_DIR" -p 5432 -U postgres >/dev/null 2>&1; then break; fi
  sleep 1
done
"$PGBIN/pg_isready" -h "$SOCKET_DIR" -p 5432 -U postgres

if ! psql -h "$SOCKET_DIR" -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='haorwatch'" | grep -q 1; then
  createdb -h "$SOCKET_DIR" -U postgres haorwatch
  if [ -f /app/seed/haorwatch.dump ]; then
    echo "[start] restoring bundled seed database"
    # The dump contains the PostGIS extension objects; restore errors are
    # surfaced but non-fatal so the API can still start on a partial restore.
    pg_restore -h "$SOCKET_DIR" -U postgres -d haorwatch --no-owner --no-privileges \
      --exit-on-error /app/seed/haorwatch.dump \
      || echo "[start] WARNING: seed restore reported errors (see above)"
  else
    echo "[start] empty database: creating PostGIS + running migrations"
    psql -h "$SOCKET_DIR" -U postgres -d haorwatch -c "CREATE EXTENSION IF NOT EXISTS postgis"
    alembic upgrade head
    python -m scripts.seed_demo
    python -m scripts.set_aoi --file data/hakaluki_aoi.geojson
  fi
fi

export DATABASE_URL="postgresql+psycopg://postgres@/haorwatch?host=$SOCKET_DIR"

echo "[start] starting API on :7860"
exec uvicorn app.main:app --host 0.0.0.0 --port 7860 --proxy-headers
