"""Feature D: timeline ordering, gaps, mixed semantics, no interpolation."""

import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import AppError
from app.main import create_app
from app.services.timeline_service import TimelineService

AREA = SimpleNamespace(id=uuid.uuid4(), slug="hakaluki-haor")

BASE = datetime(2026, 5, 1, tzinfo=timezone.utc)


def _run(days, *, version="0.1.0", obs=None, status="completed"):
    cfg = {"observation": {"type": obs}} if obs else {}
    return SimpleNamespace(
        id=uuid.uuid4(), study_area_id=AREA.id, status=status,
        observation_start=BASE + timedelta(days=days),
        observation_end=BASE + timedelta(days=days + 2),
        model_version=version, permanent_water_mask_applied=True,
        validation_status="internal_test_only", processing_config=cfg,
        created_at=BASE, completed_at=BASE + timedelta(days=days + 3),
    )


class FakeTimelineRepo:
    def __init__(self, runs, summaries):
        self.runs = runs
        self.summaries = summaries

    def timeline_runs(self, area_id, *, start=None, end=None, model_version=None, status="completed", limit=500):
        out = [r for r in self.runs if r.study_area_id == area_id and (status is None or r.status == status)]
        if model_version:
            out = [r for r in out if r.model_version == model_version]
        return out[:limit]

    def summary_of(self, run_id):
        return self.summaries.get(run_id)


class FakeAreaRepo:
    def get_by_slug(self, slug):
        return AREA if slug == "hakaluki-haor" else None


def _summary(detected, valid=1000):
    return SimpleNamespace(
        detected_flood_area_km2=Decimal(str(detected)),
        baseline_flood_area_km2=Decimal("1.5"),
        potentially_exposed_agricultural_area_km2=Decimal("0.25"),
        valid_pixel_count=valid, nodata_pixel_count=5,
    )


def _service():
    r1 = _run(0)
    r2 = _run(12, obs="temporal_composite")
    r3 = _run(40)
    failed = _run(50, status="failed")
    summaries = {r1.id: _summary(2.0), r2.id: _summary(3.0), r3.id: _summary(1.0, valid=0)}
    svc = TimelineService(repo=FakeTimelineRepo([r3, r1, failed, r2], summaries), area_repo=FakeAreaRepo())
    return svc, (r1, r2, r3)


def test_timeline_orders_and_reports_gaps():
    svc, (r1, r2, r3) = _service()
    tl = svc.timeline("hakaluki-haor")
    assert [p.analysis_id for p in tl.points] == [r1.id, r2.id, r3.id]
    assert tl.observation_count == 3
    assert tl.mixed_observation_types is True
    assert any("Mixed observation types" in w for w in tl.warnings)
    assert [g.gap_days for g in tl.gaps] == [12.0, 28.0]
    assert tl.max_gap_days == 28.0
    assert tl.points[0].detected_flood_area_km2 == 2.0
    assert tl.points[2].quality_status == "unobserved"
    assert "interpolated" in tl.note


def test_timeline_filters_by_model_version_type_and_quality():
    svc, (r1, r2, r3) = _service()
    assert svc.timeline("hakaluki-haor", model_version="0.1.0").observation_count == 3
    by_type = svc.timeline("hakaluki-haor", observation_type_filter="temporal_composite")
    assert [p.analysis_id for p in by_type.points] == [r2.id]
    by_quality = svc.timeline("hakaluki-haor", quality_status="unobserved")
    assert [p.analysis_id for p in by_quality.points] == [r3.id]
    with pytest.raises(AppError) as exc:
        svc.timeline("hakaluki-haor", quality_status="bogus")
    assert exc.value.code == "INVALID_QUALITY_STATUS"


def test_timeline_unknown_area_404():
    svc, _ = _service()
    with pytest.raises(AppError) as exc:
        svc.timeline("nope")
    assert exc.value.code == "STUDY_AREA_NOT_FOUND"


def test_history_summary_monthly_and_counts():
    svc, _ = _service()
    summary = svc.history_summary("hakaluki-haor")
    assert summary.observation_count == 3
    assert summary.observation_type_counts == {"unspecified": 2, "temporal_composite": 1}
    assert summary.monthly[0].month == "2026-05"
    assert summary.monthly[0].observation_count == 2
    assert summary.monthly[0].mean_detected_flood_area_km2 == pytest.approx(2.5)


def test_timeline_api_endpoints():
    svc, _ = _service()
    app = create_app()
    from app.api.deps import get_timeline_service

    app.dependency_overrides[get_timeline_service] = lambda: svc
    client = TestClient(app)
    resp = client.get("/api/v1/study-areas/hakaluki-haor/timeline")
    assert resp.status_code == 200, resp.text
    assert resp.json()["observation_count"] == 3
    filtered = client.get("/api/v1/study-areas/hakaluki-haor/timeline?quality_status=observed")
    assert filtered.json()["observation_count"] == 2
    summary = client.get("/api/v1/study-areas/hakaluki-haor/history/summary")
    assert summary.status_code == 200
    assert client.get("/api/v1/study-areas/unknown-slug/timeline").status_code == 404


def test_duplicate_and_missing_observation_references_are_handled():
    from app.services.timeline_service import TimelineService

    area = AREA  # same study area the _run helper attaches runs to
    dated = _run(0)
    duplicate = _run(0)  # same observation window -> zero-day gap
    undated = SimpleNamespace(
        id=uuid.uuid4(), study_area_id=area.id, status="completed",
        observation_start=None, observation_end=None, model_version="0.1.0",
        permanent_water_mask_applied=True, validation_status="not_available",
        processing_config={}, created_at=BASE + timedelta(days=5),
        completed_at=BASE + timedelta(days=6),
    )
    summaries = {dated.id: _summary(1.0), duplicate.id: _summary(2.0), undated.id: _summary(3.0)}
    svc = TimelineService(
        repo=FakeTimelineRepo([dated, duplicate, undated], summaries),
        area_repo=FakeAreaRepo(),
    )
    tl = svc.timeline("hakaluki-haor")
    by_id = {p.analysis_id: p for p in tl.points}
    # An undated run is never assigned a processing timestamp as its date.
    assert by_id[undated.id].observation_reference is None
    assert "no_observation_dates" in by_id[undated.id].warnings
    # Duplicate observation dates produce an explicit zero-day gap, not a drop.
    assert any(g.gap_days == 0.0 for g in tl.gaps)
    assert tl.latest_observation_reference == duplicate.observation_end
