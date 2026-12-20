"""Persistence for Feature C (assets/exposures) and Feature E (admin regions)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import AdminRegion, AssetExposure, ExposureAsset


class ExposureRepository:
    def __init__(self, db: Session):
        self.db = db

    # --- assets -------------------------------------------------------------

    def upsert_asset(self, asset: ExposureAsset) -> ExposureAsset:
        existing = self.db.scalars(
            select(ExposureAsset).where(
                ExposureAsset.dataset_key == asset.dataset_key,
                ExposureAsset.asset_id == asset.asset_id,
            )
        ).first()
        if existing is not None:
            for field in (
                "study_area_id", "asset_type", "name", "geometry",
                "source_attribution", "source_url", "metadata_json",
            ):
                setattr(existing, field, getattr(asset, field))
            self.db.commit()
            self.db.refresh(existing)
            return existing
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    def list_assets(self, study_area_id=None, dataset_key: str | None = None) -> list[ExposureAsset]:
        stmt = select(ExposureAsset)
        if study_area_id is not None:
            stmt = stmt.where(
                or_(
                    ExposureAsset.study_area_id == study_area_id,
                    ExposureAsset.study_area_id.is_(None),
                )
            )
        if dataset_key:
            stmt = stmt.where(ExposureAsset.dataset_key == dataset_key)
        return list(self.db.scalars(stmt.order_by(ExposureAsset.asset_type, ExposureAsset.asset_id)))

    def get_asset(self, asset_pk: uuid.UUID) -> ExposureAsset | None:
        return self.db.scalars(select(ExposureAsset).where(ExposureAsset.id == asset_pk)).first()

    # --- exposures ----------------------------------------------------------

    def replace_exposures(self, run_id, rows: list[AssetExposure]) -> list[AssetExposure]:
        self.db.execute(delete(AssetExposure).where(AssetExposure.analysis_run_id == run_id))
        for row in rows:
            self.db.add(row)
        self.db.commit()
        return self.exposures_of(run_id)

    def exposures_of(self, run_id) -> list[AssetExposure]:
        return list(
            self.db.scalars(select(AssetExposure).where(AssetExposure.analysis_run_id == run_id))
        )

    def exposure_summary_for_run(self, run_id) -> dict:
        rows = self.exposures_of(run_id)
        return {
            "asset_count": len(rows),
            "intersected_count": sum(1 for r in rows if r.intersects_detected_water is True),
            "unknown_count": sum(1 for r in rows if r.intersects_detected_water is None),
        }

    # --- admin regions ------------------------------------------------------

    def upsert_region(self, region: AdminRegion) -> AdminRegion:
        existing = self.db.scalars(
            select(AdminRegion).where(
                AdminRegion.dataset_key == region.dataset_key,
                AdminRegion.region_code == region.region_code,
            )
        ).first()
        if existing is not None:
            for field in (
                "study_area_id", "region_name", "admin_level", "geometry",
                "source_attribution", "source_url", "metadata_json",
            ):
                setattr(existing, field, getattr(region, field))
            self.db.commit()
            self.db.refresh(existing)
            return existing
        self.db.add(region)
        self.db.commit()
        self.db.refresh(region)
        return region

    def list_regions(self, study_area_id=None, dataset_key: str | None = None) -> list[AdminRegion]:
        stmt = select(AdminRegion)
        if study_area_id is not None:
            stmt = stmt.where(
                or_(
                    AdminRegion.study_area_id == study_area_id,
                    AdminRegion.study_area_id.is_(None),
                )
            )
        if dataset_key:
            stmt = stmt.where(AdminRegion.dataset_key == dataset_key)
        return list(self.db.scalars(stmt.order_by(AdminRegion.admin_level, AdminRegion.region_code)))
