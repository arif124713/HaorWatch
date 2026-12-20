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
    """In-memory repo that mimics one-transaction dataset import semantics."""

    def __init__(self):
        self.assets = []
        self.regions = []
        self.exposures = {}
        self.commits = 0
        self.rollbacks = 0
        self.fail_on_asset: str | None = None

    def sync_dataset_assets(self, dataset_key, assets, *, replace=False):
        # Stage all changes on COPIES; assign to the real store only if every
        # step succeeds (mimics one DB transaction + rollback).
        import copy as _copy

        staged = [_copy.copy(a) for a in self.assets]
        if replace:
            keep = {a.asset_id for a in assets}
            staged = [a for a in staged if not (a.dataset_key == dataset_key and a.asset_id not in keep)]
        saved = []
        for asset in assets:
            if self.fail_on_asset is not None and asset.asset_id == self.fail_on_asset:
                self.rollbacks += 1
                raise RuntimeError("simulated database failure mid-import")
            existing = next(
                (a for a in staged if a.dataset_key == asset.dataset_key and a.asset_id == asset.asset_id),
                None,
            )
            if existing is not None:
                existing.asset_type = asset.asset_type
                existing.geometry = asset.geometry
                existing.name = asset.name
                saved.append(existing)
            else:
                asset.id = uuid.uuid4()
                staged.append(asset)
                saved.append(asset)
        self.assets = staged
        if replace:
            kept_pks = {a.id for a in self.assets}
            for run_id, rows in self.exposures.items():
                self.exposures[run_id] = [r for r in rows if r.asset_id in kept_pks]
        self.commits += 1
        return saved

    def upsert_exposures(self, rows):
        if not rows:
            return []
        run_id = rows[0].analysis_run_id
        by_asset = {str(r.asset_id): r for r in self.exposures.get(run_id, [])}
        for row in rows:
            by_asset[str(row.asset_id)] = row
        self.exposures[run_id] = list(by_asset.values())
        return list(by_asset.values())

    def upsert_asset(self, asset):
        return self.sync_dataset_assets(asset.dataset_key, [asset])[0]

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


# --- review findings: transactional dataset import ---------------------------


def _svc(repo):
    area = _area()
    return AssetExposureService(
        repo=repo, analysis_repo=FakeAnalysisRepo(_run(area), None), area_repo=FakeAreaRepo(area)
    )


def _assets_data():
    return json.loads((FIXTURES / "demo_assets.geojson").read_text(encoding="utf-8"))


def test_import_success_persists_all_features():
    repo = FakeExposureRepo()
    result = _svc(repo).import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=_assets_data())
    assert result.imported == 4
    assert len(repo.assets) == 4
    assert repo.commits == 1


def test_import_db_failure_midway_rolls_back_everything():
    repo = FakeExposureRepo()
    repo.fail_on_asset = "synthetic-school-1"  # 3rd feature
    with pytest.raises(RuntimeError):
        _svc(repo).import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=_assets_data())
    assert repo.assets == []          # nothing partially imported
    assert repo.commits == 0
    assert repo.rollbacks == 1


def test_import_failure_preserves_existing_dataset_rows():
    repo = FakeExposureRepo()
    svc = _svc(repo)
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=_assets_data())
    before = {a.asset_id: a.asset_type for a in repo.assets}
    repo.fail_on_asset = "synthetic-road-1"
    modified = _assets_data()
    for f in modified["features"]:
        f["properties"]["asset_type"] = "bridge"
    with pytest.raises(RuntimeError):
        svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=modified)
    assert {a.asset_id: a.asset_type for a in repo.assets} == before  # unchanged


@pytest.mark.parametrize("bad", ["invalid_type", "duplicate_id", "invalid_geometry"])
def test_validation_failures_write_nothing(bad):
    repo = FakeExposureRepo()
    data = _assets_data()
    if bad == "invalid_type":
        data["features"][1]["properties"]["asset_type"] = "airport"
    elif bad == "duplicate_id":
        data["features"][1]["properties"]["asset_id"] = data["features"][0]["properties"]["asset_id"]
    else:
        data["features"][2]["geometry"] = {"type": "Point", "coordinates": [999.0, 24.0]}
    with pytest.raises(AppError) as exc:
        _svc(repo).import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=data)
    assert exc.value.code == "ASSET_IMPORT_INVALID"
    assert repo.assets == []
    assert repo.commits == 0


def test_reimport_upserts_without_duplicates_and_replace_prunes():
    repo = FakeExposureRepo()
    svc = _svc(repo)
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=_assets_data())
    data = _assets_data()
    data["features"][0]["properties"]["asset_type"] = "health_facility"
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=data)
    assert len(repo.assets) == 4  # upsert, no duplicates
    assert next(a for a in repo.assets if a.asset_id == "synthetic-village-1").asset_type == "health_facility"

    pruned = _assets_data()
    pruned["features"] = pruned["features"][:2]
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=pruned, replace=True)
    assert {a.asset_id for a in repo.assets} == {"synthetic-village-1", "synthetic-road-1"}


# --- review findings: fingerprint cache invalidation -------------------------


def _cache_setup(monkeypatch):
    from app.geospatial.exposure import compute_asset_exposure as real_compute

    area = _area()
    run = _run(area)
    flood = box(92.005, 24.605, 92.015, 24.615)
    repo = FakeExposureRepo()
    svc = AssetExposureService(
        repo=repo, analysis_repo=FakeAnalysisRepo(run, flood), area_repo=FakeAreaRepo(area)
    )
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=_assets_data())
    calls = {"n": 0}

    def counting(*args, **kwargs):
        calls["n"] += 1
        return real_compute(*args, **kwargs)

    monkeypatch.setattr("app.services.asset_exposure_service.compute_asset_exposure", counting)
    return svc, repo, run, calls


def test_exposure_cache_reused_when_unchanged(monkeypatch):
    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    first = calls["n"]
    assert first == 4
    svc.exposures(run.id)
    assert calls["n"] == first  # served from cache, nothing recomputed


def test_geometry_and_type_updates_trigger_recomputation(monkeypatch):
    from geoalchemy2.shape import from_shape
    from shapely.geometry import Point

    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    base = calls["n"]

    school = next(a for a in repo.assets if a.asset_id == "synthetic-school-1")
    school.geometry = from_shape(Point(92.006, 24.606), srid=4326)
    svc.exposures(run.id)
    assert calls["n"] == base + 1  # geometry change invalidated only that asset

    school.asset_type = "bridge"
    svc.exposures(run.id)
    assert calls["n"] == base + 2  # type change invalidated it again


def test_legacy_row_without_fingerprint_is_recomputed(monkeypatch):
    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    base = calls["n"]
    for row in repo.exposures[run.id]:
        row.asset_fingerprint = None  # rows written before migration 0006
    svc.exposures(run.id)
    assert calls["n"] == base + 4


def test_failed_import_does_not_invalidate_cache(monkeypatch):
    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    base = calls["n"]
    rows_before = {r.asset_id: r.asset_fingerprint for r in repo.exposures[run.id]}

    repo.fail_on_asset = "synthetic-road-1"
    data = _assets_data()
    data["features"][0]["properties"]["asset_type"] = "bridge"
    with pytest.raises(RuntimeError):
        svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=data)
    svc.exposures(run.id)
    assert calls["n"] == base
    assert {r.asset_id: r.asset_fingerprint for r in repo.exposures[run.id]} == rows_before


def test_unrelated_dataset_import_keeps_existing_cache(monkeypatch):
    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    base = calls["n"]
    repo.exposures.setdefault(run.id, [])
    repo.exposures[run.id] = list(repo.exposures[run.id])
    fingerprints_before = {r.asset_id: r.asset_fingerprint for r in repo.exposures[run.id]}

    other = {"type": "FeatureCollection", "features": [{
        "type": "Feature",
        "properties": {"asset_id": "other-1", "asset_type": "health_facility"},
        "geometry": {"type": "Point", "coordinates": [92.01, 24.61]},
    }]}
    svc.import_assets(slug="hakaluki-haor", dataset_key="other-ds", geojson=other)
    svc.exposures(run.id)
    assert calls["n"] == base + 1  # only the new asset is computed
    after = {r.asset_id: r.asset_fingerprint for r in repo.exposures[run.id]}
    for asset_id, fp in fingerprints_before.items():
        assert after[asset_id] == fp


def test_dataset_replacement_drops_removed_assets_and_their_exposures(monkeypatch):
    svc, repo, run, calls = _cache_setup(monkeypatch)
    svc.exposures(run.id)
    assert len(repo.exposures[run.id]) == 4

    pruned = _assets_data()
    pruned["features"] = pruned["features"][:2]
    svc.import_assets(slug="hakaluki-haor", dataset_key="ds", geojson=pruned, replace=True)
    assert {a.asset_id for a in repo.assets} == {"synthetic-village-1", "synthetic-road-1"}
    kept_pks = {a.id for a in repo.assets}
    assert all(r.asset_id in kept_pks for r in repo.exposures[run.id])


def test_overlapping_regions_are_flagged_as_independent_summaries():
    area = _area()
    run = _run(area)
    repo = FakeExposureRepo()
    svc = AdminRegionService(
        repo=repo, analysis_repo=FakeAnalysisRepo(run, None), area_repo=FakeAreaRepo(area)
    )
    svc.import_regions(slug="hakaluki-haor", dataset_key="synthetic-regions",
                       geojson=json.loads((FIXTURES / "demo_admin_regions.geojson").read_text(encoding="utf-8")))
    summary = svc.region_summary(run.id)
    assert summary.regions_overlap is False  # fixture regions are adjacent only

    from types import SimpleNamespace as _NS
    repo.regions.append(_NS(
        region_code="SYN-OVERLAP", region_name="Overlapping", admin_level="union",
        dataset_key="synthetic-regions",
        geometry=MultiPolygon([box(92.03, 24.60, 92.06, 24.63)]),
    ))
    assert svc.region_summary(run.id).regions_overlap is True
