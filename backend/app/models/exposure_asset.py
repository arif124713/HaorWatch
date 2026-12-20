import uuid
from datetime import datetime

from geoalchemy2 import Geometry
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, TimestampMixin, UUIDPrimaryKeyMixin


class ExposureAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """An imported point/line/polygon asset for exposure analysis (Feature C).

    Assets are operator-supplied (see ``scripts/import_assets.py``); the
    repository bundles no asset dataset. ``dataset_key`` + ``asset_id`` is
    the natural key; re-import upserts geometry/metadata.
    """

    __tablename__ = "exposure_assets"
    __table_args__ = (
        UniqueConstraint("dataset_key", "asset_id", name="uq_asset_dataset_id"),
    )

    study_area_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("study_areas.id", ondelete="SET NULL"), index=True
    )
    dataset_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    asset_id: Mapped[str] = mapped_column(String(120), nullable=False)
    asset_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200))
    geometry = mapped_column(Geometry(geometry_type="GEOMETRY", srid=4326), nullable=False)
    source_attribution: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)


class AssetExposure(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Per-run exposure result for one asset (Feature C).

    ``intersects_detected_water`` is null when the run has no detected-water
    geometry (unknown), never silently false. Distance is null when the
    asset intersects water or no water geometry exists.
    """

    __tablename__ = "asset_exposures"
    __table_args__ = (
        UniqueConstraint("analysis_run_id", "asset_id", name="uq_run_asset_exposure"),
    )

    analysis_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("exposure_assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    intersects_detected_water: Mapped[bool | None] = mapped_column(Boolean)
    asset_area_km2: Mapped[float | None] = mapped_column(Float)
    area_within_aoi_km2: Mapped[float | None] = mapped_column(Float)
    intersected_area_km2: Mapped[float | None] = mapped_column(Float)
    intersected_fraction: Mapped[float | None] = mapped_column(Float)
    asset_length_km: Mapped[float | None] = mapped_column(Float)
    intersected_length_km: Mapped[float | None] = mapped_column(Float)
    distance_to_detected_water_m: Mapped[float | None] = mapped_column(Float)
    within_aoi: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    method: Mapped[str | None] = mapped_column(Text)
    computed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Cache key for the asset state this result was computed from (geometry +
    # asset type). A row is reusable only while it matches the current asset;
    # NULL (rows written before migration 0006) is always treated as stale.
    asset_fingerprint: Mapped[str | None] = mapped_column(String(64))
