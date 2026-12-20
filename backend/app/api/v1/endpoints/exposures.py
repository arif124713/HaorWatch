import json
import uuid

from fastapi import APIRouter, Depends, Response

from app.api.deps import (
    get_admin_region_service,
    get_asset_exposure_service,
    require_operator_key,
)
from app.schemas.admin_region import (
    AdminRegionOut,
    ImportRegionsRequest,
    ImportRegionsResponse,
    RegionSummaryResponse,
)
from app.schemas.exposure import (
    AssetExposureListResponse,
    AssetExposureOut,
    AssetOut,
    ImportAssetsRequest,
    ImportAssetsResponse,
)
from app.services.admin_region_service import AdminRegionService
from app.services.asset_exposure_service import AssetExposureService

router = APIRouter()


# --- Feature C: assets -------------------------------------------------------


@router.get("/study-areas/{slug}/assets", response_model=list[AssetOut])
def list_assets(slug: str, service: AssetExposureService = Depends(get_asset_exposure_service)):
    return service.list_assets(slug)


@router.post("/admin/assets/import", response_model=ImportAssetsResponse, status_code=201)
def import_assets(
    request: ImportAssetsRequest,
    _key: str = Depends(require_operator_key),
    service: AssetExposureService = Depends(get_asset_exposure_service),
):
    return service.import_assets(
        slug=request.study_area_slug,
        dataset_key=request.dataset_key,
        geojson=request.geojson,
        source_attribution=request.source_attribution,
        source_url=request.source_url,
        replace=request.replace,
    )


@router.get("/analyses/{analysis_id}/exposures", response_model=AssetExposureListResponse)
def asset_exposures(
    analysis_id: uuid.UUID,
    service: AssetExposureService = Depends(get_asset_exposure_service),
):
    return service.exposures(analysis_id)


@router.get("/analyses/{analysis_id}/exposures/geojson")
def asset_exposures_geojson(
    analysis_id: uuid.UUID,
    service: AssetExposureService = Depends(get_asset_exposure_service),
):
    return Response(
        content=json.dumps(service.geojson(analysis_id)),
        media_type="application/geo+json",
    )


@router.get("/analyses/{analysis_id}/exposures/{asset_id}", response_model=AssetExposureOut)
def asset_exposure_detail(
    analysis_id: uuid.UUID,
    asset_id: str,
    service: AssetExposureService = Depends(get_asset_exposure_service),
):
    return service.asset_detail(analysis_id, asset_id)


# --- Feature E: administrative regions ---------------------------------------


@router.get("/study-areas/{slug}/admin-regions", response_model=list[AdminRegionOut])
def list_admin_regions(
    slug: str, service: AdminRegionService = Depends(get_admin_region_service)
):
    return service.list_regions(slug)


@router.post("/admin/admin-regions/import", response_model=ImportRegionsResponse, status_code=201)
def import_admin_regions(
    request: ImportRegionsRequest,
    _key: str = Depends(require_operator_key),
    service: AdminRegionService = Depends(get_admin_region_service),
):
    return service.import_regions(
        slug=request.study_area_slug,
        dataset_key=request.dataset_key,
        geojson=request.geojson,
        source_attribution=request.source_attribution,
        source_url=request.source_url,
    )


@router.get("/analyses/{analysis_id}/regions", response_model=RegionSummaryResponse)
def region_summary(
    analysis_id: uuid.UUID,
    service: AdminRegionService = Depends(get_admin_region_service),
):
    return service.region_summary(analysis_id)


@router.get("/analyses/{analysis_id}/regions/geojson")
def regions_geojson(
    analysis_id: uuid.UUID,
    service: AdminRegionService = Depends(get_admin_region_service),
):
    return Response(
        content=json.dumps(service.regions_geojson(analysis_id)),
        media_type="application/geo+json",
    )
