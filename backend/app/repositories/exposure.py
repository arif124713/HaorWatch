"""Persistence for Feature C (assets/exposures) and Feature E (admin regions)."""

from __future__ import annotations

import uuid

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.models import AdminRegion, AssetExposure, ExposureAsset

# Fields recomputed by exposure analysis (updated on re-use of a cache row).
_EXPOSURE_METRIC_FIELDS = (
    "intersects_detected_water", "asset_area_km2", "area_within_aoi_km2",
    "intersected_area_km2", "intersected_fraction", "asset_length_km",
    "intersected_length_km", "distance_to_detected_water_m", "within_aoi",
    "method", "computed_at", "asset_fingerprint",
)


class ExposureRepository:
    def __init__(self, db: Session):
        self.db = db

    # --- assets -------------------------------------------------------------

    _ASSET_MUTABLE_FIELDS = (
        "study_area_id", "asset_type", "name", "geometry",
        "source_attribution", "source_url", "metadata_json",
    )

    def upsert_asset(self, asset: ExposureAsset) -> ExposureAsset:
        return self.sync_dataset_assets(asset.dataset_key, [asset])[0]

    def sync_dataset_assets(
        self, dataset_key: str, assets: list[ExposureAsset], *, replace: bool = False
    ) -> list[ExposureAsset]:
        """Atomically upsert a whole dataset's assets in a single transaction.

        Either every asset is persisted or none is: on any error the
        transaction is rolled back. ``replace=True`` first removes assets of
        this dataset that are absent from ``assets`` (their exposures cascade
        via the FK), so a dataset can be pruned without orphaning results.
        """
        try:
            if replace:
                keep_ids = [a.asset_id for a in assets]
                stmt = delete(ExposureAsset).where(ExposureAsset.dataset_key == dataset_key)
                if keep_ids:
                    stmt = stmt.where(ExposureAsset.asset_id.notin_(keep_ids))
                self.db.execute(stmt)
            saved: list[ExposureAsset] = []
            for asset in assets:
                existing = self.db.scalars(
                    select(ExposureAsset).where(
                        ExposureAsset.dataset_key == asset.dataset_key,
                        ExposureAsset.asset_id == asset.asset_id,
                    )
                ).first()
                if existing is not None:
                    for field in self._ASSET_MUTABLE_FIELDS:
                        setattr(existing, field, getattr(asset, field))
                    saved.append(existing)
                else:
                    self.db.add(asset)
                    saved.append(asset)
            self.db.commit()
            for row in saved:
                self.db.refresh(row)
            return saved
        except Exception:
            self.db.rollback()
            raise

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

    def upsert_exposures(self, rows: list[AssetExposure]) -> list[AssetExposure]:
        """Persist exposure rows for a run in one transaction (by run+asset).

        A concurrent writer that inserted the same (run, asset) first yields a
        unique-constraint conflict; the loser rolls back and returns the rows
        actually persisted by the winner, so callers never keep uncommitted
        results.
        """
        from sqlalchemy.exc import IntegrityError

        if not rows:
            return []
        run_id = rows[0].analysis_run_id
        try:
            for row in rows:
                existing = self.db.scalars(
                    select(AssetExposure).where(
                        AssetExposure.analysis_run_id == row.analysis_run_id,
                        AssetExposure.asset_id == row.asset_id,
                    )
                ).first()
                if existing is not None:
                    for field in _EXPOSURE_METRIC_FIELDS:
                        setattr(existing, field, getattr(row, field))
                else:
                    self.db.add(row)
            self.db.commit()
        except IntegrityError:
            self.db.rollback()
            return self.exposures_of(run_id)
        except Exception:
            self.db.rollback()
            raise
        return self.exposures_of(run_id)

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
