import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class TimelinePoint(BaseModel):
    analysis_id: uuid.UUID
    status: str
    observation_start: datetime | None = None
    observation_end: datetime | None = None
    observation_reference: datetime | None = None
    observation_type: str = "unspecified"
    model_version: str | None = None
    validation_status: str = "not_available"
    permanent_water_mask_applied: bool = False
    detected_flood_area_km2: float | None = None
    baseline_flood_area_km2: float | None = None
    potentially_exposed_agricultural_area_km2: float | None = None
    valid_pixel_count: int | None = None
    nodata_pixel_count: int | None = None
    quality_status: str = "coverage_unknown"
    warnings: list[str] = Field(default_factory=list)


class TimelineGap(BaseModel):
    from_analysis_id: uuid.UUID
    to_analysis_id: uuid.UUID
    gap_days: float


class TimelineResponse(BaseModel):
    study_area_slug: str
    points: list[TimelinePoint]
    observation_count: int
    mixed_observation_types: bool = False
    observation_types: list[str] = Field(default_factory=list)
    gaps: list[TimelineGap] = Field(default_factory=list)
    max_gap_days: float | None = None
    latest_observation_reference: datetime | None = None
    freshness_days: float | None = None
    is_stale: bool = False
    warnings: list[str] = Field(default_factory=list)
    note: str = (
        "Points are real persisted observations only; missing observations are "
        "never interpolated and no continuous flood dynamics are inferred "
        "between sparse Sentinel-1 acquisitions."
    )


class MonthlySummary(BaseModel):
    month: str
    observation_count: int
    mean_detected_flood_area_km2: float | None = None
    mean_potentially_exposed_agricultural_area_km2: float | None = None


class HistorySummaryResponse(BaseModel):
    study_area_slug: str
    observation_count: int
    first_observation_reference: datetime | None = None
    latest_observation_reference: datetime | None = None
    freshness_days: float | None = None
    is_stale: bool = False
    observation_type_counts: dict[str, int] = Field(default_factory=dict)
    model_version_counts: dict[str, int] = Field(default_factory=dict)
    quality_status_counts: dict[str, int] = Field(default_factory=dict)
    gaps: list[TimelineGap] = Field(default_factory=list)
    max_gap_days: float | None = None
    monthly: list[MonthlySummary] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    note: str = (
        "Monthly means summarise observed acquisitions only (no interpolation); "
        "sparse months with a single observation must not be read as a trend."
    )
