import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AssetOut(BaseModel):
    id: uuid.UUID | None = None
    asset_id: str
    asset_type: str
    name: str | None = None
    dataset_key: str
    source_attribution: str | None = None
    source_url: str | None = None


class AssetExposureOut(BaseModel):
    asset_id: str
    asset_type: str
    name: str | None = None
    geometry_kind: str | None = None
    intersects_detected_water: bool | None = None
    asset_area_km2: float | None = None
    area_within_aoi_km2: float | None = None
    intersected_area_km2: float | None = None
    intersected_fraction: float | None = None
    asset_length_km: float | None = None
    intersected_length_km: float | None = None
    intersected_length_fraction: float | None = None
    distance_to_detected_water_m: float | None = None
    within_aoi: bool = True
    partially_outside_aoi: bool = False
    method: str | None = None


class AssetExposureSummary(BaseModel):
    total_assets: int = 0
    intersected_assets: int = 0
    unknown_assets: int = 0
    by_type: dict[str, int] = Field(default_factory=dict)


class AssetExposureListResponse(BaseModel):
    analysis_id: uuid.UUID
    study_area_slug: str | None = None
    observation_end: datetime | None = None
    assets: list[AssetExposureOut]
    summary: AssetExposureSummary
    note: str = (
        "Intersection with detected water indicates potential exposure of the "
        "asset geometry only; it is not evidence that a building, road, or "
        "facility is damaged, and settlement exposure is not population impact."
    )


class ImportAssetsRequest(BaseModel):
    study_area_slug: str
    dataset_key: str
    source_attribution: str | None = None
    source_url: str | None = None
    geojson: dict
    # When true, assets of this dataset absent from the payload are removed
    # (their exposure rows cascade). The whole import stays atomic.
    replace: bool = False


class ImportAssetsResponse(BaseModel):
    dataset_key: str
    imported: int
    asset_ids: list[str]
    source_attribution: str | None = None
