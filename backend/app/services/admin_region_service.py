"""Feature E: administrative-region flood/exposure summaries.

Boundaries are operator-imported (no Bangladesh admin dataset is bundled).
Summaries intersect each region with the run's persisted PostGIS layers
(ML flood, agricultural exposure, valid coverage when present) inside the
study-area AOI, computing areas in a projected CRS. Partial AOI coverage is
reported per region rather than hidden.
"""

from __future__ import annotations

from geoalchemy2.shape import from_shape

from app.core.exceptions import AppError
from app.geospatial.area import projected_area_km2
from app.geospatial.imports import ImportValidationError, parse_feature_collection
from app.geospatial.vectorize import ensure_multipolygon, geometry_to_shapely
from app.repositories.analysis import AnalysisRepository
from app.repositories.exposure import ExposureRepository
from app.repositories.study_area import StudyAreaRepository
from app.schemas.admin_region import (
    AdminRegionOut,
    ImportRegionsResponse,
    RegionSummaryOut,
    RegionSummaryResponse,
)

ADMIN_LEVELS = {"division", "district", "upazila", "union", "other"}


class AdminRegionService:
    def __init__(self, db=None, repo: ExposureRepository | None = None,
                 analysis_repo: AnalysisRepository | None = None, area_repo=None):
        self.repo = repo if repo is not None else ExposureRepository(db)
        self.analysis_repo = analysis_repo if analysis_repo is not None else AnalysisRepository(db)
        self.area_repo = area_repo if area_repo is not None else StudyAreaRepository(db)

    def list_regions(self, slug: str) -> list[AdminRegionOut]:
        area = self._area(slug)
        return [
            AdminRegionOut(
                id=getattr(r, "id", None), region_code=r.region_code,
                region_name=r.region_name, admin_level=r.admin_level,
                dataset_key=r.dataset_key,
                source_attribution=getattr(r, "source_attribution", None),
                source_url=getattr(r, "source_url", None),
            )
            for r in self.repo.list_regions(study_area_id=area.id)
        ]

    def import_regions(self, *, slug: str, dataset_key: str, geojson: dict,
                       source_attribution: str | None = None, source_url: str | None = None) -> ImportRegionsResponse:
        area = self._area(slug)
        try:
            features = parse_feature_collection(
                geojson, id_property="region_code",
                allowed_geom_types={"Polygon", "MultiPolygon"},
            )
        except ImportValidationError as exc:
            raise AppError("REGION_IMPORT_INVALID", "; ".join(exc.errors), 422) from exc

        from app.models import AdminRegion

        codes: list[str] = []
        for feat in features:
            props = feat["properties"]
            level = str(props.get("admin_level") or props.get("level") or "other").strip().lower()
            if level not in ADMIN_LEVELS:
                raise AppError(
                    "REGION_IMPORT_INVALID",
                    f"{feat['id']}: admin_level {level!r} must be one of {sorted(ADMIN_LEVELS)}.",
                    422,
                )
            geom = ensure_multipolygon(feat["geometry"])
            if geom is None:
                raise AppError("REGION_IMPORT_INVALID", f"{feat['id']}: geometry is not polygonal.", 422)
            metadata = {
                k: v for k, v in props.items()
                if k not in ("region_code", "region_name", "name", "admin_level", "level")
            }
            self.repo.upsert_region(AdminRegion(
                study_area_id=area.id,
                dataset_key=dataset_key,
                region_code=feat["id"],
                region_name=props.get("region_name") or props.get("name"),
                admin_level=level,
                geometry=from_shape(geom, srid=4326),
                source_attribution=source_attribution,
                source_url=source_url,
                metadata_json=metadata,
            ))
            codes.append(feat["id"])
        return ImportRegionsResponse(
            dataset_key=dataset_key, imported=len(codes), region_codes=codes,
            source_attribution=source_attribution,
        )

    def region_summary(self, run_id) -> RegionSummaryResponse:
        run = self._run(run_id)
        area = self._area_by_id(run.study_area_id)
        regions = self.repo.list_regions(study_area_id=area.id)
        aoi = geometry_to_shapely(getattr(area, "boundary", None))
        flood = self._layer_geometry(run.id, "ml_flood")
        exposure = self._layer_geometry(run.id, "agricultural_exposure")
        valid_cov = self._layer_geometry(run.id, "valid_coverage")

        outs: list[RegionSummaryOut] = []
        for region in regions:
            geom = geometry_to_shapely(region.geometry)
            if geom is None or geom.is_empty:
                continue
            total = round(projected_area_km2(geom), 6)
            within = geom.intersection(aoi) if aoi is not None and not aoi.is_empty else geom
            within_area = round(projected_area_km2(within), 6) if not within.is_empty else 0.0
            coverage = round(within_area / total, 6) if total > 0 else None

            def area_of(layer_geom):
                if layer_geom is None or within.is_empty:
                    return None
                hit = within.intersection(layer_geom)
                return round(projected_area_km2(hit), 6) if not hit.is_empty else 0.0

            detected = area_of(flood)
            exposed = area_of(exposure)
            valid_observed = area_of(valid_cov)
            unobserved = (
                round(within_area - valid_observed, 6)
                if valid_observed is not None and within_area is not None
                else None
            )
            outs.append(RegionSummaryOut(
                region_code=region.region_code,
                region_name=region.region_name,
                admin_level=region.admin_level,
                total_area_km2=total,
                area_within_aoi_km2=within_area,
                aoi_coverage_fraction=coverage,
                partially_covered_by_aoi=bool(coverage is not None and coverage < 0.999),
                detected_water_area_km2=detected,
                potentially_exposed_cropland_area_km2=exposed,
                valid_observed_area_km2=valid_observed,
                unobserved_area_km2=unobserved,
                detected_water_share_of_aoi_overlap_percent=(
                    round(detected / within_area * 100.0, 4)
                    if detected is not None and within_area > 0 else None
                ),
                potentially_exposed_share_of_aoi_overlap_percent=(
                    round(exposed / within_area * 100.0, 4)
                    if exposed is not None and within_area > 0 else None
                ),
            ))
        return RegionSummaryResponse(
            analysis_id=run.id,
            study_area_slug=area.slug,
            observation_end=run.observation_end,
            regions=outs,
            dataset_keys=sorted({r.dataset_key for r in regions}),
            regions_overlap=self._regions_overlap(regions),
        )

    @staticmethod
    def _regions_overlap(regions) -> bool:
        """Detect any spatial overlap between imported region polygons.

        Overlapping boundaries would make the per-region rows double-count if
        summed, so the response flags them as independent summaries.
        """
        geoms = []
        for region in regions:
            geom = geometry_to_shapely(region.geometry)
            if geom is not None and not geom.is_empty:
                geoms.append(geom)
        for i in range(len(geoms)):
            for j in range(i + 1, len(geoms)):
                if geoms[i].intersects(geoms[j]):
                    overlap = geoms[i].intersection(geoms[j])
                    if not overlap.is_empty and projected_area_km2(overlap) > 1e-9:
                        return True
        return False

    def regions_geojson(self, run_id) -> dict:
        summary = self.region_summary(run_id)
        run = self._run(run_id)
        area = self._area_by_id(run.study_area_id)
        regions = {r.region_code: r for r in self.repo.list_regions(study_area_id=area.id)}
        from shapely.geometry import mapping

        features = []
        for item in summary.regions:
            region = regions.get(item.region_code)
            if region is None:
                continue
            geom = geometry_to_shapely(region.geometry)
            if geom is None or geom.is_empty:
                continue
            features.append({
                "type": "Feature",
                "id": item.region_code,
                "geometry": mapping(geom),
                "properties": item.model_dump(exclude_none=False),
            })
        return {"type": "FeatureCollection", "features": features}

    # -- internals ------------------------------------------------------------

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
