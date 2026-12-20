import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class AdminRegionOut(BaseModel):
    id: uuid.UUID | None = None
    region_code: str
    region_name: str | None = None
    admin_level: str
    dataset_key: str
    source_attribution: str | None = None
    source_url: str | None = None


class RegionSummaryOut(BaseModel):
    region_code: str
    region_name: str | None = None
    admin_level: str
    total_area_km2: float | None = None
    area_within_aoi_km2: float | None = None
    aoi_coverage_fraction: float | None = None
    partially_covered_by_aoi: bool = False
    detected_water_area_km2: float | None = None
    potentially_exposed_cropland_area_km2: float | None = None
    valid_observed_area_km2: float | None = None
    unobserved_area_km2: float | None = None
    detected_water_share_of_aoi_overlap_percent: float | None = None
    potentially_exposed_share_of_aoi_overlap_percent: float | None = None


class RegionSummaryResponse(BaseModel):
    analysis_id: uuid.UUID
    study_area_slug: str | None = None
    observation_end: datetime | None = None
    regions: list[RegionSummaryOut]
    dataset_keys: list[str] = Field(default_factory=list)
    # True when imported region polygons overlap: the rows are independent
    # per-region summaries and must NOT be summed into a total.
    regions_overlap: bool = False
    note: str = (
        "Areas are summarised over the portion of each region inside the "
        "study-area AOI. Valid-observed/unobserved areas require the run's "
        "valid-coverage layer and are null (unavailable) when it was not "
        "persisted; mapped-cropland totals are not derivable from persisted "
        "layers and are never fabricated."
    )


class ImportRegionsRequest(BaseModel):
    study_area_slug: str
    dataset_key: str
    source_attribution: str | None = None
    source_url: str | None = None
    geojson: dict


class ImportRegionsResponse(BaseModel):
    dataset_key: str
    imported: int
    region_codes: list[str]
    source_attribution: str | None = None
