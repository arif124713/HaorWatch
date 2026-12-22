"""Backfill held-out bundle metrics onto completed analysis runs.

Runs completed before the pipeline persisted bundle evaluations have no
``analysis_metrics`` rows (the Evaluation page correctly showed
``not_available``). This idempotent script loads each completed run's model
bundle ``metrics_eval.json`` (Sen1Floods11 held-out shape only) and persists
``custom_ml`` / ``otsu_baseline`` rows, setting ``validation_status`` to
``internal_test_only``. No metric is invented: bundles without a compatible
metrics file are skipped and reported.

Usage (from backend/):
    python -m scripts.backfill_bundle_metrics [--slug hakaluki-haor] [--run-id <uuid>]
DATABASE_URL comes from the environment / backend/.env via Settings.
"""

import argparse
import json
import sys
from pathlib import Path

from sqlalchemy import select

from app.core.database import get_session_factory
from app.ml.evaluate import metrics_rows_from_bundle
from app.models import AnalysisRun, DatasetAsset
from app.repositories.analysis import AnalysisRepository
from app.repositories.study_area import StudyAreaRepository


def backfill(db, *, slug=None, run_id=None, model_root=None) -> dict:
    repo = AnalysisRepository(db)
    area_repo = StudyAreaRepository(db)
    settings_root = model_root
    if settings_root is None:
        from app.core.config import get_settings

        settings_root = get_settings().model_root

    if run_id:
        runs = [repo.get(run_id)]
        runs = [r for r in runs if r is not None]
    else:
        area = area_repo.get_by_slug(slug) if slug else None
        runs = db.scalars(
            select(AnalysisRun).where(AnalysisRun.status == "completed")
        ).all()
        if area is not None:
            runs = [r for r in runs if r.study_area_id == area.id]

    report = {"updated": [], "skipped": []}
    for run in runs:
        version = run.model_version
        if not version:
            report["skipped"].append({"run_id": str(run.id), "reason": "no model_version"})
            continue
        bundle_dir = Path(settings_root) / "unet" / version
        if not bundle_dir.exists():
            report["skipped"].append({"run_id": str(run.id), "reason": f"bundle {version} not found"})
            continue
        asset = db.scalars(
            select(DatasetAsset).where(
                DatasetAsset.dataset_key == "sen1floods11",
                DatasetAsset.study_area_id == run.study_area_id,
            )
        ).first()
        if asset is None:
            asset = repo.upsert_dataset_asset(DatasetAsset(
                study_area_id=run.study_area_id,
                dataset_key="sen1floods11",
                display_name="Sen1Floods11 (HandLabeled)",
                provider="Cloud to Street / NASA",
                data_type="raster",
                source_url="https://github.com/cloudtostreet/Sen1Floods11",
                source_version="v1.1",
                resolution_m=10.0,
                metadata_json={"label_type": "hand_labelled"},
            ))
        rows, meta = metrics_rows_from_bundle(bundle_dir, run.id, asset.id)
        if not rows:
            report["skipped"].append({"run_id": str(run.id), "reason": "no compatible metrics_eval.json"})
            continue
        repo.replace_metrics(run.id, rows)
        repo.update_run(
            run,
            validation_status=meta.get("validation_status", run.validation_status),
            validation_note=meta.get("validation_note", run.validation_note),
        )
        report["updated"].append(str(run.id))
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Backfill bundle held-out metrics onto completed runs.")
    parser.add_argument("--slug", default=None)
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--model-root", default=None)
    args = parser.parse_args(argv)

    factory = get_session_factory()
    with factory() as db:
        report = backfill(db, slug=args.slug, run_id=args.run_id, model_root=args.model_root)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
