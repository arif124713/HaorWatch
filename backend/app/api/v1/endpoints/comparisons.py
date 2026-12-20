import uuid

from fastapi import APIRouter, Depends

from app.api.deps import get_comparison_service, require_operator_key
from app.schemas.comparison import (
    CompareAnalysesRequest,
    ComparisonLayersResponse,
    ComparisonResponse,
)
from app.services.comparison_service import ComparisonService

router = APIRouter()


@router.post("/analyses/compare", response_model=ComparisonResponse, status_code=201)
def create_comparison(
    request: CompareAnalysesRequest,
    _key: str = Depends(require_operator_key),
    service: ComparisonService = Depends(get_comparison_service),
):
    return service.create_comparison(request.earlier_analysis_id, request.later_analysis_id)


@router.get("/comparisons/{comparison_id}", response_model=ComparisonResponse)
def get_comparison(
    comparison_id: uuid.UUID,
    service: ComparisonService = Depends(get_comparison_service),
):
    return service.get_comparison(comparison_id)


@router.get("/comparisons/{comparison_id}/metrics", response_model=ComparisonResponse)
def comparison_metrics(
    comparison_id: uuid.UUID,
    service: ComparisonService = Depends(get_comparison_service),
):
    return service.metrics(comparison_id)


@router.get("/comparisons/{comparison_id}/layers", response_model=ComparisonLayersResponse)
def comparison_layers(
    comparison_id: uuid.UUID,
    service: ComparisonService = Depends(get_comparison_service),
):
    return service.layers(comparison_id)
