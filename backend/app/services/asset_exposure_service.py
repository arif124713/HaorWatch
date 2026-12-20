"""Feature C: village/infrastructure exposure over imported assets.

Assets are operator-imported GeoJSON (EPSG:4326) stored in PostGIS; no asset
dataset is bundled. Exposure is computed geometrically against the run's
persisted ML flood layer and cached per (run, asset), following the report
service's compute-on-first-read precedent. Settlement exposure describes
boundary overlap only -- no population values are invented.
"""

from __future__ import annotations

import logging
from collections import Counter
from datetime import datetime, timezone

from geoalchemy2.shape import from_shape

from app.core.exceptions import AppError
from app.geospatial.exposure import ASSET_TYPES, asset_fingerprint, compute_asset_exposure
from app.geospatial.imports import ImportValidationError, parse_feature_collection
from app.geospatial.vectorize import geometry_to_shapely
from app.repositories.analysis import AnalysisRepository
from app.repositories.exposure import ExposureRepository
from app.repositories.study_area import StudyAreaRepository
from app.schemas.exposure import (
    AssetExposureListResponse,
    AssetExposureOut,
    AssetExposureSummary,
    AssetOut,
    ImportAssetsResponse,
)

logger = logging.getLogger("haorwatch")


class AssetExposureService:
    def __init__(self, db=None, repo: ExposureRepository | None = None,
                 analysis_repo: AnalysisRepository | None = None, area_repo=None):
        self.repo = repo if repo is not None else ExposureRepository(db)
        self.analysis_repo = analysis_repo if analysis_repo is not None else AnalysisRepository(db)
        self.area_repo = area_repo if area_repo is not None else StudyAreaRepository(db)

    # -- catalogue / import ---------------------------------------------------

    def list_assets(self, slug: str) -> list[AssetOut]:
        area = self._area(slug)
        return [
            AssetOut(
                id=getattr(a, "id", None),
                asset_id=a.asset_id,
                asset_type=a.asset_type,
                name=a.name,
                dataset_key=a.dataset_key,
                source_attribution=getattr(a, "source_attribution", None),
                source_url=getattr(a, "source_url", None),
            )
            for a in self.repo.list_assets(study_area_id=area.id)
        ]

    def import_assets(self, *, slug: str, dataset_key: str, geojson: dict,
                      source_attribution: str | None = None, source_url: str | None = None,
                      replace: bool = False) -> ImportAssetsResponse:
        """Import one asset dataset atomically (all features or none).

        Every feature is validated (geometry, id, type, duplicates) *before*
        any write. The repository then persists the whole dataset in one
        transaction; a database failure rolls the complete import back.
        """
        area = self._area(slug)
        try:
            features = parse_feature_collection(
                geojson, id_property="asset_id", required_properties=("asset_type",)
            )
        except ImportValidationError as exc:
            raise AppError("ASSET_IMPORT_INVALID", "; ".join(exc.errors), 422) from exc

        from app.models import ExposureAsset

        prepared: list[ExposureAsset] = []
        for feat in features:
            props = feat["properties"]
            asset_type = str(props.get("asset_type", "other")).strip().lower()
            if asset_type not in ASSET_TYPES:
                raise AppError(
                    "ASSET_IMPORT_INVALID",
                    f"{feat['id']}: asset_type {asset_type!r} must be one of {sorted(ASSET_TYPES)}.",
                    422,
                )
            metadata = {
                k: v for k, v in props.items()
                if k not in ("asset_id", "asset_type", "name")
            }
            prepared.append(ExposureAsset(
                study_area_id=area.id,
                dataset_key=dataset_key,
                asset_id=feat["id"],
                asset_type=asset_type,
                name=props.get("name"),
                geometry=from_shape(feat["geometry"], srid=4326),
                source_attribution=source_attribution,
                source_url=source_url,
                metadata_json=metadata,
            ))

        from sqlalchemy.exc import IntegrityError

        try:
            saved = self.repo.sync_dataset_assets(dataset_key, prepared, replace=replace)
        except IntegrityError as exc:
            raise AppError(
                "ASSET_IMPORT_CONFLICT",
                "Asset import violated a database constraint and was rolled back entirely.",
                409,
            ) from exc
        return ImportAssetsResponse(
            dataset_key=dataset_key,
            imported=len(saved),
            asset_ids=[a.asset_id for a in saved],
            source_attribution=source_attribution,
        )

    # -- exposure -------------------------------------------------------------

    def exposures(self, run_id) -> AssetExposureListResponse:
        run = self._run(run_id)
        area = self._area_by_id(run.study_area_id)
        assets = self.repo.list_assets(study_area_id=area.id)
        cached = {}
        rows = []
        exposures_of = getattr(self.repo, "exposures_of", None)
        if exposures_of is not None:
            rows = exposures_of(run.id)
        asset_by_pk = {str(getattr(a, "id", a.asset_id)): a for a in assets}
        for row in rows:
            asset = asset_by_pk.get(str(row.asset_id))
            if asset is not None:
                cached[asset.asset_id] = row
        if not assets:
            return AssetExposureListResponse(
                analysis_id=run.id, study_area_slug=area.slug,
                observation_end=run.observation_end, assets=[],
                summary=AssetExposureSummary(),
            )
        fingerprints = {
            a.asset_id: asset_fingerprint(geometry_to_shapely(a.geometry), a.asset_type)
            for a in assets
        }
        cache_complete = all(
            a.asset_id in cached
            and getattr(cached[a.asset_id], "asset_fingerprint", None) == fingerprints[a.asset_id]
            for a in assets
        )
        if cache_complete:
            return self._response(
                run, area, [self._row_to_out(a, cached[a.asset_id]) for a in assets]
            )

        flood_geom = self._layer_geometry(run.id, "ml_flood")
        aoi_geom = geometry_to_shapely(getattr(area, "boundary", None))
        computed: list[AssetExposureOut] = []
        new_rows = []
        from app.models import AssetExposure

        for asset in assets:
            fingerprint = fingerprints[asset.asset_id]
            cached_row = cached.get(asset.asset_id)
            # A cached row is reusable only while it was computed from the
            # asset's current state; a NULL (legacy) or mismatched fingerprint
            # forces recomputation so stale metrics are never served.
            if cached_row is not None and getattr(cached_row, "asset_fingerprint", None) == fingerprint:
                computed.append(self._row_to_out(asset, cached_row))
                continue
            metrics = compute_asset_exposure(
                geometry_to_shapely(asset.geometry), flood_geom,
                asset_type=asset.asset_type, aoi_geom=aoi_geom,
            )
            computed.append(AssetExposureOut(
                asset_id=asset.asset_id, asset_type=asset.asset_type, name=asset.name,
                geometry_kind=metrics["geometry_kind"],
                intersects_detected_water=metrics["intersects_detected_water"],
                asset_area_km2=metrics["asset_area_km2"],
                area_within_aoi_km2=metrics["area_within_aoi_km2"],
                intersected_area_km2=metrics["intersected_area_km2"],
                intersected_fraction=metrics["intersected_fraction"],
                asset_length_km=metrics["asset_length_km"],
                intersected_length_km=metrics["intersected_length_km"],
                intersected_length_fraction=metrics["intersected_length_fraction"],
                distance_to_detected_water_m=metrics["distance_to_detected_water_m"],
                within_aoi=metrics["within_aoi"],
                partially_outside_aoi=metrics["partially_outside_aoi"],
                method=metrics["method"],
            ))
            new_rows.append(AssetExposure(
                analysis_run_id=run.id, asset_id=asset.id,
                intersects_detected_water=metrics["intersects_detected_water"],
                asset_area_km2=metrics["asset_area_km2"],
                area_within_aoi_km2=metrics["area_within_aoi_km2"],
                intersected_area_km2=metrics["intersected_area_km2"],
                intersected_fraction=metrics["intersected_fraction"],
                asset_length_km=metrics["asset_length_km"],
                intersected_length_km=metrics["intersected_length_km"],
                distance_to_detected_water_m=metrics["distance_to_detected_water_m"],
                within_aoi=metrics["within_aoi"],
                method=metrics["method"],
                computed_at=datetime.now(timezone.utc),
                asset_fingerprint=fingerprint,
            ))
        if new_rows:
            # One transaction for the freshly computed rows; concurrent writers
            # resolve through the unique constraint inside the repository.
            self.repo.upsert_exposures(new_rows)
        return self._response(run, area, computed)

    def asset_detail(self, run_id, asset_id: str) -> AssetExposureOut:
        resp = self.exposures(run_id)
        for item in resp.assets:
            if item.asset_id == asset_id:
                return item
        raise AppError("ASSET_NOT_FOUND", "Asset exposure was not found for this analysis.", 404)

    def geojson(self, run_id) -> dict:
        resp = self.exposures(run_id)
        run = self._run(run_id)
        area = self._area_by_id(run.study_area_id)
        assets = {a.asset_id: a for a in self.repo.list_assets(study_area_id=area.id)}
        from shapely.geometry import mapping

        features = []
        for item in resp.assets:
            asset = assets.get(item.asset_id)
            if asset is None:
                continue
            geom = geometry_to_shapely(asset.geometry)
            if geom is None or geom.is_empty:
                continue
            features.append({
                "type": "Feature",
                "id": item.asset_id,
                "geometry": mapping(geom),
                "properties": item.model_dump(exclude_none=False),
            })
        return {"type": "FeatureCollection", "features": features}

    # -- internals ------------------------------------------------------------

    def _row_to_out(self, asset, row) -> AssetExposureOut:
        geom = geometry_to_shapely(getattr(asset, "geometry", None))
        return AssetExposureOut(
            asset_id=asset.asset_id, asset_type=asset.asset_type, name=asset.name,
            geometry_kind=geom.geom_type if geom is not None else None,
            intersects_detected_water=row.intersects_detected_water,
            asset_area_km2=row.asset_area_km2,
            area_within_aoi_km2=row.area_within_aoi_km2,
            intersected_area_km2=row.intersected_area_km2,
            intersected_fraction=row.intersected_fraction,
            asset_length_km=row.asset_length_km,
            intersected_length_km=row.intersected_length_km,
            intersected_length_fraction=(
                round(row.intersected_length_km / row.asset_length_km, 6)
                if row.intersected_length_km is not None and row.asset_length_km
                else None
            ),
            distance_to_detected_water_m=row.distance_to_detected_water_m,
            within_aoi=bool(row.within_aoi),
            partially_outside_aoi=bool(
                row.area_within_aoi_km2 is not None and row.asset_area_km2 is not None
                and row.area_within_aoi_km2 < row.asset_area_km2 - 1e-9
            ),
            method=row.method,
        )

    def _response(self, run, area, outs) -> AssetExposureListResponse:
        return AssetExposureListResponse(
            analysis_id=run.id,
            study_area_slug=area.slug,
            observation_end=run.observation_end,
            assets=outs,
            summary=AssetExposureSummary(
                total_assets=len(outs),
                intersected_assets=sum(1 for o in outs if o.intersects_detected_water is True),
                unknown_assets=sum(1 for o in outs if o.intersects_detected_water is None),
                by_type=dict(Counter(o.asset_type for o in outs)),
            ),
        )

    def _layer_geometry(self, run_id, layer_key):
        layer = self.analysis_repo.layer(run_id, layer_key)
        if layer is None or not layer.available:
            return None
        return geometry_to_shapely(layer.geometry)

    def _run(self, run_id):
        run = self.analysis_repo.get(run_id)
        if run is None:
            raise AppError("ANALYSIS_NOT_FOUND", "Analysis was not found.", 404)
        return run

    def _area(self, slug):
        area = self.area_repo.get_by_slug(slug)
        if area is None:
            raise AppError("STUDY_AREA_NOT_FOUND", "Study area was not found.", 404)
        return area

    def _area_by_id(self, area_id):
        get_by_id = getattr(self.area_repo, "get_by_id", None)
        area = get_by_id(area_id) if get_by_id else None
        if area is None:
            for candidate in self.area_repo.list_active():
                if str(candidate.id) == str(area_id):
                    return candidate
            raise AppError("STUDY_AREA_NOT_FOUND", "Study area was not found.", 404)
        return area
