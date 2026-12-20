"""Assemble and upload the HaorWatch API Hugging Face Docker Space.

Stages the backend (code, the default U-Net bundle, the pilot AOI) plus an
optional seed database dump into a temporary directory together with the
Space Dockerfile/start.sh, then creates (or updates) the Space repository.

Usage (from backend/, with a write-scoped HF token):

    set HF_TOKEN=hf_...
    ..\\venv\\Scripts\\python.exe deploy\\hf-space\\assemble_and_push.py \
        --repo-id <user>/haorwatch-api \
        --db-dump deploy\\hf-space\\seed\\haorwatch.dump \
        --push-secrets

    # Create the seed dump from the local PostGIS container first:
    docker exec haworwatch-db-1 pg_dump -U postgres -Fc haorwatch \
        > backend\\deploy\\hf-space\\seed\\haorwatch.dump

Notes:
* The token comes from HF_TOKEN (never committed). Model weights and the dump
  are uploaded to the Space, not to Git.
* --push-secrets copies GEE project / operator key / CORS / Gemini settings
  from backend/.env into Space secrets (values are never printed).
"""

from __future__ import annotations

import argparse
import os
import shutil
import sys
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[2]
HF_DIR = Path(__file__).resolve().parent

CODE_ITEMS = ["app", "scripts", "alembic", "alembic.ini", "requirements.txt", "requirements-ml.txt"]
MODEL_DIR = BACKEND / "models" / "unet"
DEFAULT_BUNDLE_POINTER = MODEL_DIR / "default.txt"
AOI_FILE = BACKEND / "data" / "hakaluki_aoi.geojson"


def _read_env_file(path: Path) -> dict:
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


def stage(target: Path, *, db_dump: Path | None) -> None:
    for item in CODE_ITEMS:
        src = BACKEND / item
        dst = target / item
        if src.is_dir():
            shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache"))
        else:
            shutil.copy2(src, dst)

    if not DEFAULT_BUNDLE_POINTER.exists():
        raise SystemExit(f"missing {DEFAULT_BUNDLE_POINTER}; register a model bundle first")
    version = DEFAULT_BUNDLE_POINTER.read_text(encoding="utf-8").strip()
    bundle = MODEL_DIR / version
    if not bundle.exists():
        raise SystemExit(f"default bundle {version!r} not found at {bundle}")
    (target / "models" / "unet").mkdir(parents=True)
    shutil.copytree(bundle, target / "models" / "unet" / version)
    shutil.copy2(DEFAULT_BUNDLE_POINTER, target / "models" / "unet" / "default.txt")

    if AOI_FILE.exists():
        (target / "data").mkdir(exist_ok=True)
        shutil.copy2(AOI_FILE, target / "data" / AOI_FILE.name)

    if db_dump is not None and db_dump.exists():
        (target / "seed").mkdir()
        shutil.copy2(db_dump, target / "seed" / "haorwatch.dump")
        print(f"  seed dump: {db_dump.name} ({db_dump.stat().st_size / 1e6:.2f} MB)")
    else:
        print("  no seed dump: the Space will migrate + seed an empty database")

    for name in ("README.md", "Dockerfile", "start.sh"):
        shutil.copy2(HF_DIR / name, target / name)


def push(target: Path, repo_id: str, *, private: bool, push_secrets: bool) -> str:
    from huggingface_hub import HfApi

    token = os.environ.get("HF_TOKEN")
    if not token:
        raise SystemExit("HF_TOKEN is not set (create a write token at https://huggingface.co/settings/tokens)")
    api = HfApi(token=token)
    user = api.whoami()["name"]
    repo_id = repo_id.replace("<user>", user)
    url = api.create_repo(repo_id=repo_id, repo_type="space", space_sdk="docker",
                         private=private, exist_ok=True)
    api.upload_folder(repo_id=repo_id, repo_type="space", folder_path=str(target))

    if push_secrets:
        env = _read_env_file(BACKEND / ".env")
        secrets = {
            "GOOGLE_EARTH_ENGINE_PROJECT": env.get("GOOGLE_EARTH_ENGINE_PROJECT", ""),
            "OPERATOR_API_KEY": env.get("OPERATOR_API_KEY", ""),
            "GEMINI_API_KEY": env.get("GEMINI_API_KEY", ""),
            "GEMINI_MODEL": env.get("GEMINI_MODEL", "gemini-2.0-flash"),
            "LLM_PROVIDER": env.get("LLM_PROVIDER", "none"),
            "CORS_ORIGINS": "https://haorwatch.vercel.app,http://localhost:5173,http://127.0.0.1:5173",
        }
        for key, value in secrets.items():
            if value:
                api.add_space_secret(repo_id=repo_id, key=key, value=value)
                print(f"  secret set: {key}")
    return f"https://huggingface.co/spaces/{repo_id}"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Assemble and push the HaorWatch HF Docker Space.")
    parser.add_argument("--repo-id", default="<user>/haorwatch-api")
    parser.add_argument("--db-dump", default=None, help="Seed database dump (pg_dump -Fc)")
    parser.add_argument("--private", action="store_true")
    parser.add_argument("--push-secrets", action="store_true",
                        help="Copy GEE/operator/CORS/Gemini settings from backend/.env to Space secrets")
    parser.add_argument("--stage-only", action="store_true", help="Build the staging folder but do not upload")
    parser.add_argument("--stage-dir", default=None)
    args = parser.parse_args(argv)

    dump = Path(args.db_dump) if args.db_dump else None
    target = Path(args.stage_dir) if args.stage_dir else Path(tempfile.mkdtemp(prefix="haorwatch-space-"))
    print(f"staging into {target}")
    stage(target, db_dump=dump)
    if args.stage_only:
        return 0
    url = push(target, args.repo_id, private=args.private, push_secrets=args.push_secrets)
    print(f"Space: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
