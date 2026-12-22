"""Deploy the HaorWatch API to Render (free tier) via the Render REST API.

Creates (or reuses) a free PostgreSQL database and a free Docker web service
in the caller's Render workspace, sets environment variables, triggers a
deploy, and polls until it is live or failed.

Usage:
    set RENDER_API_KEY=rnd_...        (create at dashboard.render.com > Settings > API Keys)
    python deploy/render/deploy_via_api.py

Environment values for OPERATOR_API_KEY / GOOGLE_EARTH_ENGINE_PROJECT /
Gemini are read from backend/.env (never printed). DATABASE_URL is taken
from the created database's connection string.
"""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

import httpx

API = "https://api.render.com/v1"
BACKEND_ENV = Path(__file__).resolve().parents[2] / ".env"
REPO_URL = "https://github.com/arif124713/HaorWatch"
BRANCH = "feat/geospatial-intelligence-upgrade"
DB_NAME = "haorwatch-db"
SERVICE_NAME = "haorwatch-api"
REGION = "oregon"


def _read_env(path: Path) -> dict:
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


def _get(client, path, **params):
    r = client.get(f"{API}{path}", params=params)
    r.raise_for_status()
    return r.json()


def _post(client, path, payload):
    r = client.post(f"{API}{path}", json=payload)
    if r.status_code >= 400:
        raise SystemExit(f"POST {path} failed ({r.status_code}): {r.text[:500]}")
    return r.json() if r.content else {}


def _find(items, name):
    for item in items or []:
        obj = item.get("cursor") and item or item
        record = item.get("service") or item.get("postgres") or item
        if isinstance(record, dict) and record.get("name") == name:
            return record
    return None


def main() -> int:
    token = os.environ.get("RENDER_API_KEY")
    if not token:
        raise SystemExit("RENDER_API_KEY is not set (dashboard.render.com > Settings > API Keys).")
    client = httpx.Client(headers={"Authorization": f"Bearer {token}", "Accept": "application/json"}, timeout=60)

    owners = _get(client, "/owners")
    if not owners:
        raise SystemExit("No Render workspace found for this API key.")
    owner_id = owners[0]["owner"]["id"] if "owner" in owners[0] else owners[0]["id"]
    print(f"workspace: {owners[0].get('owner', owners[0]).get('name', owner_id)}")

    # --- database (free PostgreSQL 16; PostGIS via CREATE EXTENSION) ---
    db = _find(_get(client, "/postgres", ownerId=owner_id, limit=20), DB_NAME)
    connection_string = None
    if db is None:
        print(f"creating free PostgreSQL '{DB_NAME}' ...")
        created = _post(client, "/postgres", {
            "name": DB_NAME, "ownerId": owner_id, "plan": "free",
            "region": REGION, "version": "16",
        })
        # The connection string is only returned in the CREATE response;
        # later GETs omit it. Capture it before anything else.
        record = created.get("postgres", created) if isinstance(created, dict) else created
        connection_string = record.get("connectionString")
        db = record
    db_id = db["id"]
    if not connection_string:
        for _ in range(30):
            detail = _get(client, f"/postgres/{db_id}")
            record = detail.get("postgres", detail) if isinstance(detail, dict) else detail
            if record.get("connectionString"):
                connection_string = record["connectionString"]
                break
            time.sleep(10)
    # The Render API does not return connection strings; the dashboard shows
    # the internal connection string on the database page. Accept it via env.
    connection_string = os.environ.get("RENDER_DB_CONNECTION_STRING") or connection_string
    if not connection_string:
        print("WARNING: no database connection string yet "
              "(set RENDER_DB_CONNECTION_STRING from the DB page and re-run).")
    print(f"database ready: {DB_NAME} ({db_id})")

    # --- web service (free Docker) ---
    service = _find(_get(client, "/services", ownerId=owner_id, type="web_service", limit=100), SERVICE_NAME)
    if service is None:
        print(f"creating free web service '{SERVICE_NAME}' ...")
        created = _post(client, "/services", {
            "type": "web_service",
            "name": SERVICE_NAME,
            "ownerId": owner_id,
            "repo": REPO_URL,
            "branch": BRANCH,
            "plan": "free",
            "serviceDetails": {
                "runtime": "docker",
                "region": REGION,
                "envSpecificDetails": {
                    "dockerContext": "backend",
                    "dockerfilePath": "./backend/Dockerfile",
                    "dockerCommand": "",
                },
                "healthCheckPath": "/api/v1/health",
                "plan": "free",
            },
        })
        service = created.get("service", created) if isinstance(created, dict) else created
    service_id = service["id"]
    print(f"service: {SERVICE_NAME} ({service_id})")

    # Repair/confirm Docker build settings (context must be backend/, where
    # the Dockerfile lives). Without this Render builds from the repo root
    # and fails to find ./Dockerfile.
    patch = client.patch(
        f"{API}/services/{service_id}",
        json={"serviceDetails": {"envSpecificDetails": {
            "dockerContext": "backend", "dockerfilePath": "./backend/Dockerfile", "dockerCommand": "",
        }}},
    )
    if patch.status_code >= 400:
        raise SystemExit(f"patching service failed ({patch.status_code}): {patch.text[:400]}")
    print("docker build settings confirmed (context=backend, dockerfile=./Dockerfile)")

    local_env = _read_env(BACKEND_ENV)
    env_vars = ([{"key": "DATABASE_URL", "value": connection_string}] if connection_string else []) + [
        {"key": "CORS_ORIGINS", "value": "https://haorwatch.vercel.app,http://localhost:5173,http://127.0.0.1:5173"},
        {"key": "DEFAULT_STUDY_AREA_SLUG", "value": local_env.get("DEFAULT_STUDY_AREA_SLUG", "hakaluki-haor")},
    ]
    for key in ("OPERATOR_API_KEY", "GOOGLE_EARTH_ENGINE_PROJECT", "GEMINI_API_KEY", "GEMINI_MODEL", "LLM_PROVIDER"):
        if local_env.get(key):
            env_vars.append({"key": key, "value": local_env[key]})
    r = client.put(f"{API}/services/{service_id}/env-vars", json=env_vars)
    if r.status_code >= 400:
        r = client.post(f"{API}/services/{service_id}/env-vars", json=env_vars)
    if r.status_code >= 400:
        raise SystemExit(f"setting env vars failed ({r.status_code}): {r.text[:500]}")
    print(f"env vars set: {[e['key'] for e in env_vars]}")

    print("triggering deploy ...")
    _post(client, f"/services/{service_id}/deploys", {"clearCache": "do_not_clear"})

    deadline = time.time() + 1800
    last_status = ""
    while time.time() < deadline:
        deploys = _get(client, f"/services/{service_id}/deploys", limit=1)
        if deploys:
            last_status = str(deploys[0].get("deploy", deploys[0]).get("status", "")).lower()
        if last_status in ("live",):
            svc = _get(client, f"/services/{service_id}")
            record = svc.get("service", svc) if isinstance(svc, dict) else svc
            url = record.get("serviceDetails", {}).get("url") or f"https://{SERVICE_NAME}.onrender.com"
            print(f"DEPLOYED: {url}")
            return 0
        if last_status in ("build_failed", "update_failed", "deactivated", "canceled"):
            raise SystemExit(f"deploy ended with status={last_status}; check Render logs for the service.")
        print(f"  status: {last_status or 'pending'}")
        time.sleep(30)
    raise SystemExit("Timed out waiting for deploy (check the Render dashboard).")


if __name__ == "__main__":
    sys.exit(main())
