"""Feature A: change categories, nodata semantics, validation, API contract."""

import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient
from rasterio.transform import Affine

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.geospatial.change import (
    CATEGORY_NEWLY_DETECTED_WATER,
    CATEGORY_PERSISTENT_WATER,
    CATEGORY_UNOBSERVED,
    CATEGORY_WATER_RETREAT,
    categorize_change,
    compute_change,
)
from app.geospatial.grid import GridMismatchError
from app.main import create_app
from app.services.comparison_service import ComparisonService, RunRaster

PX = 0.0001  # 10 m x 10 m in km2
TRANSFORM = Affine(10, 0, 0, 0, -10, 0)


def _arrays():
    earlier = np.array([[True, True, False], [False, False, True]])
    later = np.array([[True, False, True], [False, True, True]])
    valid = np.ones((2, 3), dtype=bool)
    valid[1, 2] = False  # unobserved in earlier
    return earlier, valid.copy(), later, valid.copy()


def test_categories_partition():
    e, ev, l, lv = _arrays()
    codes = categorize_change(e, ev, l, lv)
    assert codes[0, 0] == CATEGORY_PERSISTENT_WATER
    assert codes[0, 1] == CATEGORY_WATER_RETREAT
    assert codes[0, 2] == CATEGORY_NEWLY_DETECTED_WATER
    assert codes[1, 2] == CATEGORY_UNOBSERVED


def test_unobserved_is_never_dry_land():
    e, ev, l, lv = _arrays()
    lv[0, 0] = False
    codes = categorize_change(e, ev, l, lv)
    assert codes[0, 0] == CATEGORY_UNOBSERVED


def test_shape_mismatch_raises_grid_error():
    with pytest.raises(GridMismatchError):
        categorize_change(np.ones((2, 2), bool), np.ones((2, 2), bool),
                          np.ones((3, 3), bool), np.ones((3, 3), bool))


def test_compute_change_metrics_and_net_on_jointly_observed():
    e, ev, l, lv = _arrays()
    result = compute_change(e, ev, l, lv, pixel_area_km2=PX)
    m = result.metrics()
    assert m["newly_detected_area_km2"] == pytest.approx(2 * PX)
    assert m["retreat_area_km2"] == pytest.approx(PX)
    assert m["persistent_area_km2"] == pytest.approx(PX)
    # Jointly observed: earlier water = 2px (cells 0,0 and 0,1), later = 3px
    # (0,0 / 0,2 / 1,1). Net = +1px.
    assert m["net_change_km2"] == pytest.approx(PX)
    assert m["percent_change"] == pytest.approx(50.0)
    assert m["jointly_observed_pixel_count"] == 5
    assert m["unobserved_pixel_count"] == 1


def test_percent_change_null_when_no_earlier_water():
    z = np.zeros((2, 2), dtype=bool)
    v = np.ones((2, 2), dtype=bool)
    result = compute_change(z, v, np.ones((2, 2), dtype=bool), v, pixel_area_km2=PX)
    assert result.percent_change is None
    assert result.net_change_km2 == pytest.approx(4 * PX)


def test_compute_change_rejects_bad_pixel_area():
    z = np.zeros((1, 1), dtype=bool)
    with pytest.raises(ValueError):
        compute_change(z, z, z, z, pixel_area_km2=0)


# --- service-level validation (synthetic runs, injected raster loader) ----


def _run(area_id, *, days=0, version="0.1.0", status="completed", obs_type=None):
    cfg = {}
    if obs_type:
        cfg["observation"] = {"type": obs_type}
    cfg["grid"] = {
        "crs": "EPSG:32646", "width": 3, "height": 2,
        "transform": [10, 0, 0, 0, -10, 0], "resolution_m": 10.0,
    }
    return SimpleNamespace(
        id=uuid.uuid4(), study_area_id=area_id, status=status,
        observation_start=datetime(2026, 5, 1, tzinfo=timezone.utc) + timedelta(days=days),
        observation_end=datetime(2026, 5, 13, tzinfo=timezone.utc) + timedelta(days=days),
        model_name="HaorWatch Flood Classifier", model_version=version,
        permanent_water_mask_applied=True, validation_status="not_available",
        processing_config=cfg, created_at=datetime(2026, 5, 1, tzinfo=timezone.utc),
        completed_at=datetime(2026, 5, 14, tzinfo=timezone.utc),
    )


class FakeComparisonRepo:
    def __init__(self, runs):
        self.runs = {r.id: r for r in runs}
        self.saved = {}
        self._by_id = {}

    def get(self, run_id):
        return self.runs.get(run_id)

    def layers_of(self, run_id):
        return [SimpleNamespace(layer_key="ml_flood", available=True)] if run_id in self.runs else []

    def comparison_for_pair(self, earlier_id, later_id):
        return self.saved.get((earlier_id, later_id))

    def save_comparison(self, row):
        key = (row.earlier_run_id, row.later_run_id)
        if key not in self.saved:
            row.id = uuid.uuid4()
            row.created_at = datetime.now(timezone.utc)
            self.saved[key] = row
            self._by_id[row.id] = row
        return self.saved[key]

    def get_comparison(self, comparison_id):
        return self._by_id.get(comparison_id)


def _service(runs, masks):
    repo = FakeComparisonRepo(runs)

    def loader(run_id):
        mask, valid = masks[run_id]
        return RunRaster(mask=mask, valid=valid, transform=TRANSFORM, crs="EPSG:32646")

    return ComparisonService(repo=repo, raster_loader=loader), repo


def _setup():
    area = uuid.uuid4()
    earlier = _run(area, days=0)
    later = _run(area, days=30, version="0.2.0", obs_type="temporal_composite")
    e, ev, l, lv = _arrays()
    svc, repo = _service([earlier, later], {earlier.id: (e, ev), later.id: (l, lv)})
    return svc, repo, earlier, later


def test_service_computes_and_persists_comparison():
    svc, repo, earlier, later = _setup()
    resp = svc.create_comparison(earlier.id, later.id)
    assert resp.status == "completed"
    assert resp.newly_detected_area_km2 == pytest.approx(2 * PX)
    assert resp.percent_change == pytest.approx(50.0)
    # Model-version difference is recorded, not silent.
    assert any("Model versions differ" in s for s in resp.limitations)
    again = svc.create_comparison(earlier.id, later.id)
    assert again.comparison_id == resp.comparison_id
    assert len(repo.saved) == 1


def test_service_rejects_study_area_mismatch():
    svc, repo, earlier, later = _setup()
    other = _run(uuid.uuid4(), days=60)
    repo.runs[other.id] = other
    e, ev, l, lv = _arrays()
    svc.raster_loader = lambda rid: RunRaster(mask=e, valid=ev, transform=TRANSFORM, crs="EPSG:32646")
    with pytest.raises(AppError) as exc:
        svc.create_comparison(earlier.id, other.id)
    assert exc.value.code == "COMPARISON_STUDY_AREA_MISMATCH"


def test_service_rejects_incomplete_run_and_wrong_temporal_order():
    svc, repo, earlier, later = _setup()
    queued = _run(earlier.study_area_id, days=60, status="processing")
    repo.runs[queued.id] = queued
    with pytest.raises(AppError) as exc:
        svc.create_comparison(earlier.id, queued.id)
    assert exc.value.code == "COMPARISON_RUN_NOT_COMPLETED"

    with pytest.raises(AppError) as exc:
        svc.create_comparison(later.id, earlier.id)  # swapped order
    assert exc.value.code == "COMPARISON_TEMPORAL_ORDER_INVALID"


def test_service_rejects_missing_ml_layer():
    svc, repo, earlier, later = _setup()
    svc.repo.layers_of = lambda rid: []
    with pytest.raises(AppError) as exc:
        svc.create_comparison(earlier.id, later.id)
    assert exc.value.code == "COMPARISON_LAYER_UNAVAILABLE"


def test_service_rejects_grid_mismatch_in_rasters():
    svc, repo, earlier, later = _setup()
    base = svc.raster_loader

    def loader(run_id):
        r = base(run_id)
        if run_id == later.id:
            return RunRaster(mask=np.zeros((5, 5), bool), valid=np.ones((5, 5), bool),
                             transform=TRANSFORM, crs="EPSG:32646")
        return r

    svc.raster_loader = loader
    with pytest.raises(AppError) as exc:
        svc.create_comparison(earlier.id, later.id)
    assert exc.value.code == "COMPARISON_GRID_MISMATCH"


def test_service_layers_return_categories():
    svc, repo, earlier, later = _setup()
    resp = svc.create_comparison(earlier.id, later.id)
    layers = svc.layers(resp.comparison_id)
    by_key = {i["layer_key"]: i for i in layers.layers}
    assert by_key["newly_detected_water"]["available"] is True
    assert by_key["newly_detected_water"]["area_km2"] == pytest.approx(2 * PX)
    assert by_key["unobserved"]["area_km2"] == pytest.approx(PX)
    assert by_key["newly_detected_water"]["geometry"]["type"] == "MultiPolygon"


def test_comparison_api_requires_operator_key_and_roundtrips():
    svc, repo, earlier, later = _setup()
    app = create_app()
    from app.api.deps import get_comparison_service

    app.dependency_overrides[get_comparison_service] = lambda: svc
    client = TestClient(app)
    url = "/api/v1/analyses/compare"
    payload = {"earlier_analysis_id": str(earlier.id), "later_analysis_id": str(later.id)}

    assert client.post(url, json=payload).status_code == 401
    key = get_settings().operator_api_key
    created = client.post(url, json=payload, headers={"X-Operator-Key": key})
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["newly_detected_area_km2"] == pytest.approx(2 * PX)

    fetched = client.get(f"/api/v1/comparisons/{body['comparison_id']}")
    assert fetched.status_code == 200
    metrics = client.get(f"/api/v1/comparisons/{body['comparison_id']}/metrics")
    assert metrics.status_code == 200
    layers = client.get(f"/api/v1/comparisons/{body['comparison_id']}/layers")
    assert layers.status_code == 200
    assert client.get(f"/api/v1/comparisons/{uuid.uuid4()}").status_code == 404
