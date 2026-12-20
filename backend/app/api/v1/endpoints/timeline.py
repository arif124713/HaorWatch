from datetime import datetime

from fastapi import APIRouter, Depends, Query

from app.api.deps import get_timeline_service
from app.schemas.timeline import HistorySummaryResponse, TimelineResponse
from app.services.timeline_service import TimelineService

router = APIRouter()


@router.get("/study-areas/{slug}/timeline", response_model=TimelineResponse)
def study_area_timeline(
    slug: str,
    start: datetime | None = Query(default=None),
    end: datetime | None = Query(default=None),
    model_version: str | None = Query(default=None),
    observation_type: str | None = Query(default=None),
    quality_status: str | None = Query(default=None),
    limit: int = Query(default=500, ge=1, le=1000),
    service: TimelineService = Depends(get_timeline_service),
):
    return service.timeline(
        slug,
        start=start,
        end=end,
        model_version=model_version,
        observation_type_filter=observation_type,
        quality_status=quality_status,
        limit=limit,
    )


@router.get("/study-areas/{slug}/history/summary", response_model=HistorySummaryResponse)
def study_area_history_summary(
    slug: str,
    limit: int = Query(default=500, ge=1, le=1000),
    service: TimelineService = Depends(get_timeline_service),
):
    return service.history_summary(slug, limit=limit)
