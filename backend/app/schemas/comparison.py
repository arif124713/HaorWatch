import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class CompareAnalysesRequest(BaseModel):
    earlier_analysis_id: uuid.UUID
    later_analysis_id: uuid.UUID


class ComparisonResponse(BaseModel):
    comparison_id: uuid.UUID
    study_area_id: uuid.UUID
    earlier_analysis_id: uuid.UUID
    later_analysis_id: uuid.UUID
    status: str
    earlier_observation_end: datetime | None = None
    later_observation_end: datetime | None = None
    earlier_model_version: str | None = None
    later_model_version: str | None = None
    earlier_flood_area_km2: float | None = None
    later_flood_area_km2: float | None = None
    newly_detected_area_km2: float | None = None
    retreat_area_km2: float | None = None
    persistent_area_km2: float | None = None
    net_change_km2: float | None = None
    percent_change: float | None = None
    jointly_observed_fraction: float | None = None
    category_areas_km2: dict[str, float] = Field(default_factory=dict)
    available_layers: list[str] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    methodology: str | None = None
    grid: dict | None = None
    created_at: datetime | None = None


class ComparisonLayersResponse(BaseModel):
    comparison_id: uuid.UUID
    layers: list[dict]
    # Recomputed layer areas are cross-checked against the persisted comparison
    # metrics; ``False`` means the two disagree (e.g. rasters changed after the
    # comparison was stored) and the metrics endpoint may be out of date.
    metrics_consistent: bool | None = None
    metrics_note: str | None = None
