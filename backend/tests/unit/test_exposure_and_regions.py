"""Features C+E: import validation, exposure math, region summaries, API."""

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from shapely.geometry import MultiPolygon, Polygon, box, shape

from app.core.exceptions import AppError
from app.geospatial.exposure import compute_asset_exposure
from app.geospatial.imports import ImportValidationError, parse_feature_collection
from app.main import create_app
from app.services.admin_region_service import AdminRegionService
from app.services.asset_exposure_service import AssetExposureService

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _fc(features):
    return {"type": "FeatureCollection", "features": features}


def test_parse_valid_fixture():
    data = json.loads((FIXTURES / "demo_assets.geojson").read_text(encoding="utf-8"))
    parsed = parse_feature_collection(data, id_property="asset_id", required_properties=("asset_type",))
    assert [p["id"] for p in parsed][0] == "synthetic-village-1"
    assert len(parsed) == 4


def test_parse_rejects_duplicates_invalid_and_out_of_range():
    good = {"type": "Feature", "properties": {"asset_id": "a1"},
            "geometry": {"type": "Point", "coordinates": [92.0, 24.6]}}
    dup = _fc([good, good])
    with pytest.raises(ImportValidationError) as exc:
        parse_feature_collection(dup, id_property="asset_id")
    assert any("duplicate" in e for e in exc.value.errors)

    bowtie = _fc([{"type": "Feature", "properties": {"asset_id": "bad"},
                   "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [2, 2], [2, 0], [0, 2], [0, 0]]]}}])
    with pytest.raises(ImportValidationError):
        parse_feature_collection(bowtie, id_property="asset_id")

    oor = _fc([{"type": "Feature", "properties": {"asset_id": "x"},
                "geometry": {"type": "Point", "coordinates": [200.0, 24.0]}}])
    with pytest.raises(ImportValidationError):
        parse_feature_collection(oor, id_property="asset_id")

    with pytest.raises(ImportValidationError):
        parse_feature_collection({"type": "FeatureCollection", "features": []}, id_property="asset_id")
    with pytest.raises(ImportValidationError):
        parse_feature_collection({"type": "Feature", "properties": {}}, id_property="asset_id")


def test_polygon_exposure_partial_intersection():
    asset = box(92.0, 24.6, 92.02, 24.62)
    flood = box(92.01, 24.6, 92.03, 24.62)
    out = compute_asset_exposure(asset, flood, asset_type="settlement_polygon")
    assert out["intersects_detected_water"] is True
    assert out["intersected_fraction"] == pytest.approx(0.5, abs=0.02)
    assert out["asset_area_km2"] > 0


def test_point_exposure_and_distance():
    point = shape({"type": "Point", "coordinates": [92.01, 24.61]})
    flood = box(92.005, 24.605, 92.015, 24.615)
    hit = compute_asset_exposure(point, flood, asset_type="school")
    assert hit["intersects_detected_water"] is True
    assert hit["distance_to_detected_water_m"] is None

    far = shape({"type": "Point", "coordinates": [92.10, 24.70]})
    miss = compute_asset_exposure(far, flood, asset_type="health_facility")
    assert miss["intersects_detected_water"] is False
    assert miss["distance_to_detected_water_m"] is not None
    assert miss["distance_to_detected_water_m"] > 1000


def test_missing_flood_geometry_is_unknown_not_false():
    asset = box(92.0, 24.6, 92.01, 24.61)
    out = compute_asset_exposure(asset, None, asset_type="settlement_polygon")
    assert out["intersects_detected_water"] is None
    assert out["asset_area_km2"] is not None
    assert out["intersected_area_km2"] is None


def test_road_length_exposure():
    from shapely.geometry import LineString

    road = LineString([(92.0, 24.61), (92.02, 24.61)])
    flood = box(92.01, 24.60, 92.03, 24.62)
    out = compute_asset_exposure(road, flood, asset_type="road")
    assert out["intersects_detected_water"] is True
    assert out["intersected_length_fraction"] == pytest.approx(0.5, abs=0.05)
    assert out["asset_length_km"] == pytest.approx(2.0, rel=0.05)


# --- services with fakes -----------------------------------------------------


def _area():
    return SimpleNamespace(
        id=uuid.uuid4(), slug="hakaluki-haor",
        boundary=MultiPolygon([box(91.98, 24.58, 92.06, 24.66)]),
    )


class FakeExposureRepo:
    def __init__(self):
        self.assets = []
        self.regions = []
        self.exposures = {}

    def upsert_asset(self, asset):
        asset.id = uuid.uuid4()
        self.assets.append(asset)
        return asset

    def list_assets(self, study_area_id=None, dataset_key=None):
        return list(self.assets)

    def exposures_of(self, run_id):
        return list(self.exposures.get(run_id, []))

    def replace_exposures(self, run_id, rows):
        self.exposures[run_id] = list(rows)
        return rows

    def upsert_region(self, region):
        region.id = uuid.uuid4()
        self.regions.append(region)
        return region

    def list_regions(self, study_area_id=None, dataset_key=None):
        return list(self.regions)


class FakeAnalysisRepo:
    def __init__(self, run, flood_geom):
        self.run = run
        self.flood = flood_geom

    def get(self, run_id):
        return self.run

    def layer(self, run_id, layer_key):
        if layer_key == "ml_flood":
            return SimpleNamespace(available=True, geometry=self.flood)
        return SimpleNamespace(available=False, geometry=None)


class FakeAreaRepo:
    def __init__(self, area):
        self.area = area

    def get_by_slug(self, slug):
        return self.area if slug == self.area.slug else None

    def get_by_id(self, area_id):
        return self.area if area_id == self.area.id else None

    def list_active(self):
        return [self.area]


def _run(area):
    return SimpleNamespace(
        id=uuid.uuid4(), study_area_id=area.id, status="completed",
        observation_end=datetime(2026, 5, 13, tzinfo=timezone.utc),
    )


def test_asset_service_import_compute_and_persist():
    area = _area()
    run = _run(area)
    flood = box(92.005, 24.605, 92.015, 24.615)
    repo = FakeExposureRepo()
    svc = AssetExposureService(
        repo=repo,
        analysis_repo=FakeAnalysisRepo(run, flood),
        area_repo=FakeAreaRepo(area),
    )
    data = json.loads((FIXTURES / "demo_assets.geojson").read_text(encoding="utf-8"))
    result = svc.import_assets(slug="hakaluki-haor", dataset_key="synthetic-test",
                               geojson=data, source_attribution="test fixture")
    assert result.imported == 4

    first = svc.exposures(run.id)
    by_id = {a.asset_id: a for a in first.assets}
    assert by_id["synthetic-school-1"].intersects_detected_water is True
    assert by_id["synthetic-clinic-1"].intersects_detected_water is False
    # Clinic lies outside the synthetic AOI: unobserved there, so no distance
    # is reported (null), and within_aoi is False.
    assert by_id["synthetic-clinic-1"].distance_to_detected_water_m is None
    assert by_id["synthetic-clinic-1"].within_aoi is False
    assert by_id["synthetic-road-1"].intersected_length_km is not None
    assert first.summary.total_assets == 4
    assert first.summary.intersected_assets >= 1

    second = svc.exposures(run.id)  # served from persisted rows
    assert [a.asset_id for a in second.assets] == [a.asset_id for a in first.assets]
    assert len(repo.exposures[run.id]) == 4

    detail = svc.asset_detail(run.id, "synthetic-school-1")
    assert detail.asset_type == "school"
    with pytest.raises(AppError) as exc:
        svc.asset_detail(run.id, "nope")
    assert exc.value.code == "ASSET_NOT_FOUND"

    geojson = svc.geojson(run.id)
    assert len(geojson["features"]) == 4
    assert geojson["features"][0]["properties"]["asset_id"]


def test_asset_import_rejects_bad_type_and_bad_geojson():
    area = _area()
    repo = FakeExposureRepo()
    svc = AssetExposureService(repo=repo, analysis_repo=FakeAnalysisRepo(_run(area), None),
                               area_repo=FakeAreaRepo(area))
    bad_type = _fc([{"type": "Feature",
                     "properties": {"asset_id": "x", "asset_type": "airport"},
                     "geometry": {"type": "Point", "coordinates": [92.0, 24.6]}}])
    with pytest.raises(AppError) as exc:
        svc.import_assets(slug="hakaluki-haor", dataset_key="d", geojson=bad_type)
    assert exc.value.code == "ASSET_IMPORT_INVALID"


def test_region_service_summary_partial_coverage():
    area = _area()  # AOI x 91.98..92.06, y 24.58..24.66
    run = _run(area)
    flood = box(91.99, 24.59, 92.05, 24.65)
    exposure_geom = box(92.0, 24.6, 92.01, 24.61)
    repo = FakeExposureRepo()
    analysis_repo = FakeAnalysisRepo(run, flood)

    def layer(run_id, key):
        geoms = {"ml_flood": flood, "agricultural_exposure": exposure_geom,
                 "valid_coverage": box(91.98, 24.58, 92.05, 24.66)}
        g = geoms.get(key)
        return SimpleNamespace(available=g is not None, geometry=g)

    analysis_repo.layer = layer
    svc = AdminRegionService(repo=repo, analysis_repo=analysis_repo, area_repo=FakeAreaRepo(area))
    data = json.loads((FIXTURES / "demo_admin_regions.geojson").read_text(encoding="utf-8"))
    result = svc.import_regions(slug="hakaluki-haor", dataset_key="synthetic-regions",
                                geojson=data, source_attribution="test fixture")
    assert result.imported == 2

    summary = svc.region_summary(run.id)
    by_code = {r.region_code: r for r in summary.regions}
    assert by_code["SYN-UPZ-1"].partially_covered_by_aoi is False
    assert by_code["SYN-UPZ-1"].detected_water_area_km2 > 0
    assert by_code["SYN-UPZ-1"].potentially_exposed_cropland_area_km2 > 0
    assert by_code["SYN-UNI-1"].partially_covered_by_aoi is True  # extends past AOI east edge
    assert by_code["SYN-UPZ-1"].valid_observed_area_km2 is not None
    assert by_code["SYN-UPZ-1"].unobserved_area_km2 is not None
    assert summary.dataset_keys == ["synthetic-regions"]

    geojson = svc.regions_geojson(run.id)
    assert len(geojson["features"]) == 2
    assert geojson["features"][0]["properties"]["region_code"]


def test_region_import_rejects_non_polygon():
    area = _area()
    svc = AdminRegionService(repo=FakeExposureRepo(),
                             analysis_repo=FakeAnalysisRepo(_run(area), None),
                             area_repo=FakeAreaRepo(area))
    point = _fc([{"type": "Feature", "properties": {"region_code": "X"},
                  "geometry": {"type": "Point", "coordinates": [92.0, 24.6]}}])
    with pytest.raises(AppError) as exc:
        svc.import_regions(slug="hakaluki-haor", dataset_key="d", geojson=point)
    assert exc.value.code == "REGION_IMPORT_INVALID"


def test_exposure_and_region_api_contract():
    area = _area()
    run = _run(area)
    flood = box(92.005, 24.605, 92.015, 24.615)
    repo = FakeExposureRepo()
    asset_svc = AssetExposureService(repo=repo, analysis_repo=FakeAnalysisRepo(run, flood),
                                     area_repo=FakeAreaRepo(area))
    region_svc = AdminRegionService(repo=repo, analysis_repo=FakeAnalysisRepo(run, flood),
                                    area_repo=FakeAreaRepo(area))
    assets_data = json.loads((FIXTURES / "demo_assets.geojson").read_text(encoding="utf-8"))
    asset_svc.import_assets(slug="hakaluki-haor", dataset_key="synthetic-test", geojson=assets_data)
    regions_data = json.loads((FIXTURES / "demo_admin_regions.geojson").read_text(encoding="utf-8"))
    region_svc.import_regions(slug="hakaluki-haor", dataset_key="synthetic-regions", geojson=regions_data)

    app = create_app()
    from app.api.deps import get_admin_region_service, get_asset_exposure_service

    app.dependency_overrides[get_asset_exposure_service] = lambda: asset_svc
    app.dependency_overrides[get_admin_region_service] = lambda: region_svc
    client = TestClient(app)

    assets = client.get("/api/v1/study-areas/hakaluki-haor/assets")
    assert assets.status_code == 200 and len(assets.json()) == 4
    exposures = client.get(f"/api/v1/analyses/{run.id}/exposures")
    assert exposures.status_code == 200, exposures.text
    assert exposures.json()["summary"]["total_assets"] == 4
    detail = client.get(f"/api/v1/analyses/{run.id}/exposures/synthetic-school-1")
    assert detail.status_code == 200
    geojson = client.get(f"/api/v1/analyses/{run.id}/exposures/geojson")
    assert geojson.status_code == 200
    assert geojson.headers["content-type"].startswith("application/geo+json")

    regions = client.get(f"/api/v1/study-areas/hakaluki-haor/admin-regions")
    assert regions.status_code == 200 and len(regions.json()) == 2
    summary = client.get(f"/api/v1/analyses/{run.id}/regions")
    assert summary.status_code == 200, summary.text
    rgeo = client.get(f"/api/v1/analyses/{run.id}/regions/geojson")
    assert rgeo.status_code == 200

    # Imports are operator-protected.
    assert client.post("/api/v1/admin/assets/import", json={
        "study_area_slug": "hakaluki-haor", "dataset_key": "d", "geojson": assets_data,
    }).status_code == 401
