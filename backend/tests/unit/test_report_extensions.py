"""Feature F: structured snapshot, extra sections, JSON + PDF endpoints,
and guards that enrichment never breaks legacy fake repositories."""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.services.report_pdf import render_text_pdf
from app.services.report_service import PROMPT_VERSION, ReportService
from tests.unit.test_report_template import FakeRepo, make_run


def _rich_run_and_summary():
    run, summary = make_run(dict(
        detected_flood_area_km2=10.0,
        potentially_exposed_agricultural_area_km2=2.0,
        potentially_exposed_agricultural_share_percent=20.0,
        valid_pixel_count=1000, nodata_pixel_count=100,
    ))
    run.processing_config = {
        "observation": {"type": "temporal_composite", "image_count": 3},
        "ml": {"checkpoint_sha256": "abc123", "probability_threshold": 0.4},
    }
    summary.summary_metadata = {
        "confidence_summary": {"category_areas_km2": {"high_confidence_water": 7.5}},
        "model_baseline_disagreement": {"disagreement_area_km2": 3.25},
    }
    return run, summary


class RichRepo(FakeRepo):
    def get(self, analysis_id):
        return self.run if str(analysis_id) == str(self.run.id) else None

    def layers_of(self, run_id):
        return [SimpleNamespace(layer_key="ml_flood", available=True),
                SimpleNamespace(layer_key="baseline_flood", available=False)]

    def comparison_for_run(self, run_id):
        return SimpleNamespace(
            id=uuid.uuid4(), earlier_run_id=uuid.uuid4(), later_run_id=run_id,
            metrics={"newly_detected_area_km2": 1.5, "retreat_area_km2": 0.5,
                     "persistent_area_km2": 8.0, "net_change_km2": 1.0, "percent_change": 11.1},
        )


def test_snapshot_includes_semantics_coverage_confidence_comparison():
    run, summary = _rich_run_and_summary()
    service = ReportService(repo=RichRepo(run, summary), llm=None)
    snap = service._snapshot(run)
    assert snap["observation_type"] == "temporal_composite"
    assert snap["valid_pixel_count"] == 1000
    assert snap["valid_fraction"] == pytest.approx(1000 / 1100, abs=1e-6)
    assert snap["model_checkpoint_sha256"] == "abc123"
    assert snap["available_layers"] == ["ml_flood"]
    assert snap["confidence_summary"]["category_areas_km2"]["high_confidence_water"] == 7.5
    assert snap["comparison"]["newly_detected_area_km2"] == 1.5
    assert snap["generation"]["prompt_version"] == PROMPT_VERSION
    assert snap["methodology"]


def test_template_en_includes_extra_sections_only_when_present():
    run, summary = _rich_run_and_summary()
    service = ReportService(repo=RichRepo(run, summary), llm=None)
    body = service.get_report(run.id, "en").body
    assert "Observation type: temporal_composite" in body
    assert "1000 valid pixels" in body
    assert "High-confidence detected water (model score): 7.50 km2" in body
    assert "disagreement area: 3.25 km2" in body
    assert "newly detected 1.50 km2" in body


def test_legacy_fake_repo_still_works_and_no_invented_digits():
    run, summary = make_run()  # no processing_config attr, plain FakeRepo
    service = ReportService(repo=FakeRepo(run, summary), llm=None)
    body = service.get_report(run.id, "bn").body
    digits = [t for t in body.split() if t.replace(",", "").replace(".", "").isdigit()]
    assert digits == []


def test_structured_report_exposes_snapshot():
    run, summary = _rich_run_and_summary()
    service = ReportService(repo=RichRepo(run, summary), llm=None)
    structured = service.get_report_structured(run.id, "en")
    assert structured["prompt_version"] == PROMPT_VERSION
    assert structured["structured_data"]["model_version"] == "0.1.0"
    assert structured["structured_data"]["detected_flood_area_km2"] == 10.0


def test_response_carries_structured_data():
    run, summary = _rich_run_and_summary()
    service = ReportService(repo=RichRepo(run, summary), llm=None)
    report = service.get_report(run.id, "en")
    assert report.structured_data is not None
    assert report.structured_data["analysis_id"] == str(run.id)


def test_pdf_rendering_en_ok_bn_documented_failure():
    pdf = render_text_pdf("Title", ["Hello world (ok)"])
    assert pdf.startswith(b"%PDF-")
    assert b"%%EOF" in pdf
    with pytest.raises(UnicodeEncodeError):
        render_text_pdf("শিরোনাম", ["বাংলা"])


def test_report_json_and_pdf_endpoints():
    run, summary = _rich_run_and_summary()
    service = ReportService(repo=RichRepo(run, summary), llm=None)
    app = create_app()
    from app.api.deps import get_report_service

    app.dependency_overrides[get_report_service] = lambda: service
    client = TestClient(app)

    js = client.get(f"/api/v1/analyses/{run.id}/reports/en/json")
    assert js.status_code == 200, js.text
    assert js.json()["structured_data"]["valid_pixel_count"] == 1000

    pdf = client.get(f"/api/v1/analyses/{run.id}/reports/en/pdf")
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-")
    assert "attachment" in pdf.headers["content-disposition"]

    bn_pdf = client.get(f"/api/v1/analyses/{run.id}/reports/bn/pdf")
    assert bn_pdf.status_code == 503
    assert bn_pdf.json()["error"]["code"] == "PDF_FONT_UNAVAILABLE"

    assert client.get(f"/api/v1/analyses/{uuid.uuid4()}/reports/en/json").status_code == 404
