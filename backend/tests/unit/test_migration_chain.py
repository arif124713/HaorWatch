"""Migration chain: single head 0001 -> 0005, forward-only, models agree."""

import ast
from pathlib import Path

from sqlalchemy import UniqueConstraint

VERSIONS = Path(__file__).resolve().parents[2] / "alembic" / "versions"


def _revisions():
    revs = {}
    for path in sorted(VERSIONS.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        values = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id in ("revision", "down_revision"):
                    values[target.id] = ast.literal_eval(node.value)
        revs[path.name] = values
    return revs


def test_single_head_chain_through_0006():
    revs = _revisions()
    by_revision = {v["revision"]: v for v in revs.values()}
    assert set(by_revision) == {
        "0001_initial",
        "0002_report_run_language_unique",
        "0003_analysis_comparisons",
        "0004_exposure_assets",
        "0005_admin_regions",
        "0006_asset_exposure_fingerprint",
    }
    # Exactly one root and every down_revision links to the previous head.
    roots = [r for r, v in by_revision.items() if v["down_revision"] is None]
    assert roots == ["0001_initial"]
    assert by_revision["0002_report_run_language_unique"]["down_revision"] == "0001_initial"
    assert by_revision["0003_analysis_comparisons"]["down_revision"] == "0002_report_run_language_unique"
    assert by_revision["0004_exposure_assets"]["down_revision"] == "0003_analysis_comparisons"
    assert by_revision["0005_admin_regions"]["down_revision"] == "0004_exposure_assets"
    assert by_revision["0006_asset_exposure_fingerprint"]["down_revision"] == "0005_admin_regions"
    referenced = {v["down_revision"] for v in by_revision.values() if v["down_revision"]}
    heads = set(by_revision) - referenced
    assert heads == {"0006_asset_exposure_fingerprint"}


def test_new_models_declare_expected_unique_constraints():
    from app.models import AdminRegion, AnalysisComparison, AssetExposure, ExposureAsset

    def unique_names(model):
        return {
            c.name for c in model.__table__.constraints
            if isinstance(c, UniqueConstraint)
        }

    assert "uq_comparison_earlier_later" in unique_names(AnalysisComparison)
    assert "uq_asset_dataset_id" in unique_names(ExposureAsset)
    assert "uq_run_asset_exposure" in unique_names(AssetExposure)
    assert "uq_region_dataset_code" in unique_names(AdminRegion)
