"""DB integration for Feature A/C/E tables (comparisons, assets, regions).

Runs only with a reachable HAORWATCH_TEST_DATABASE_URL (guarded by
``_test_db``). Creates the real ORM tables inside a unique isolated schema
and drops only that schema; never touches ``public`` application rows.
PostGIS extension schema is discovered, not assumed.
"""

import uuid

import pytest
from geoalchemy2.shape import from_shape
from shapely.geometry import Point, Polygon
from sqlalchemy import create_engine, event, func, select, text
from sqlalchemy.orm import sessionmaker

from tests.integration._test_db import (
    build_search_path,
    discover_extension_schemas,
    quote_ident,
    resolve_target,
)

_TARGET = resolve_target()
TEST_URL = _TARGET.url

pytestmark = pytest.mark.skipif(
    _TARGET.skip_reason is not None, reason=_TARGET.skip_reason or ""
)


@pytest.fixture(scope="module")
def isolated_schema():
    schema = f"haorwatch_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(TEST_URL)
    with admin.begin() as conn:
        conn.execute(text(f"CREATE SCHEMA {quote_ident(schema)}"))
    try:
        yield schema
    finally:
        with admin.begin() as conn:
            conn.execute(text(f"DROP SCHEMA IF EXISTS {quote_ident(schema)} CASCADE"))
        admin.dispose()


@pytest.fixture(scope="module")
def engine(isolated_schema):
    eng = create_engine(TEST_URL)
    ext_schemas = discover_extension_schemas(eng)
    # The catalog query above opened a pooled connection WITHOUT the
    # search_path listener; dispose so every later connection is fresh and
    # isolated (otherwise create_all/drop_all would target the public schema).
    eng.dispose()
    path = build_search_path(isolated_schema, ext_schemas)

    @event.listens_for(eng, "connect")
    def _set_path(dbapi_conn, _rec):  # noqa: ANN001
        cur = dbapi_conn.cursor()
        try:
            cur.execute(f"SET search_path TO {path}")
        finally:
            cur.close()

    from app.models import (
        AdminRegion,
        AnalysisComparison,
        AnalysisRun,
        AssetExposure,
        ExposureAsset,
        StudyArea,
    )

    tables = [
        StudyArea.__table__, AnalysisRun.__table__, AnalysisComparison.__table__,
        ExposureAsset.__table__, AssetExposure.__table__, AdminRegion.__table__,
    ]
    with eng.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    from app.models.base import Base

    # checkfirst=False: the search_path pins the isolated schema first, so the
    # tables are always created there. With checkfirst=True an alembic-migrated
    # public schema would make SQLAlchemy skip creation and silently use public.
    Base.metadata.create_all(eng, tables=tables, checkfirst=False)
    yield eng
    Base.metadata.drop_all(eng, tables=tables, checkfirst=False)
    eng.dispose()


@pytest.fixture(scope="module")
def seeded(engine):
    from app.models import AnalysisRun, StudyArea

    factory = sessionmaker(bind=engine, expire_on_commit=False)
    with factory() as db:
        area = StudyArea(slug=f"test-haor-{uuid.uuid4().hex[:8]}", name="Test Haor", boundary=None)
        db.add(area)
        db.flush()
        runs = []
        for i in range(2):
            run = AnalysisRun(
                study_area_id=area.id, status="completed",
                analysis_label=f"run {i}", processing_config={},
            )
            db.add(run)
            runs.append(run)
        db.commit()
        return {"area_id": area.id, "run_ids": [r.id for r in runs], "factory": factory}


def test_comparison_pair_uniqueness_and_asset_upsert(engine, seeded):
    from app.models import AdminRegion, AnalysisComparison, ExposureAsset
    from app.repositories.analysis import AnalysisRepository
    from app.repositories.exposure import ExposureRepository

    factory = seeded["factory"]
    earlier_id, later_id = seeded["run_ids"]
    with factory() as db:
        repo = AnalysisRepository(db)
        first = repo.save_comparison(AnalysisComparison(
            study_area_id=seeded["area_id"], earlier_run_id=earlier_id,
            later_run_id=later_id, status="completed", metrics={"net_change_km2": 1.0},
            comparison_config={},
        ))
        again = repo.save_comparison(AnalysisComparison(
            study_area_id=seeded["area_id"], earlier_run_id=earlier_id,
            later_run_id=later_id, status="completed", metrics={"net_change_km2": 9.9},
            comparison_config={},
        ))
        assert again.id == first.id
        assert repo.get_comparison(first.id).metrics["net_change_km2"] == 1.0
        assert repo.comparison_for_run(later_id).id == first.id

        expo = ExposureRepository(db)
        geom = from_shape(Polygon([(92.0, 24.6), (92.01, 24.6), (92.01, 24.61), (92.0, 24.61)]), srid=4326)
        a1 = expo.upsert_asset(ExposureAsset(
            study_area_id=seeded["area_id"], dataset_key="ds1", asset_id="a1",
            asset_type="school", geometry=geom))
        a2 = expo.upsert_asset(ExposureAsset(
            study_area_id=seeded["area_id"], dataset_key="ds1", asset_id="a1",
            asset_type="school", name="Renamed", geometry=from_shape(Point(92.005, 24.605), srid=4326)))
        assert a2.id == a1.id
        count = db.scalar(select(func.count()).select_from(ExposureAsset).where(
            ExposureAsset.dataset_key == "ds1"))
        assert count == 1

        region = expo.upsert_region(AdminRegion(
            study_area_id=seeded["area_id"], dataset_key="ds1", region_code="R1",
            region_name="Region 1", admin_level="union", geometry=geom))
        assert region.id is not None
        regions = expo.list_regions(study_area_id=seeded["area_id"])
        assert [r.region_code for r in regions] == ["R1"]


def test_asset_dataset_import_is_atomic_in_db(engine, seeded):
    """A failure midway through a dataset import leaves NO rows behind."""
    from geoalchemy2.shape import from_shape as _from_shape
    from shapely.geometry import Point as _Point

    from app.models import ExposureAsset
    from app.repositories.exposure import ExposureRepository

    factory = seeded["factory"]
    with factory() as db:
        repo = ExposureRepository(db)
        good = ExposureAsset(
            study_area_id=seeded["area_id"], dataset_key="atomic-ds", asset_id="ok-1",
            asset_type="road", geometry=_from_shape(_Point(92.0, 24.6), srid=4326),
        )
        # asset_id exceeds varchar(120): a real DB constraint failure on commit.
        oversized = ExposureAsset(
            study_area_id=seeded["area_id"], dataset_key="atomic-ds", asset_id="x" * 200,
            asset_type="school", geometry=_from_shape(_Point(92.01, 24.61), srid=4326),
        )
        with pytest.raises(Exception):
            repo.sync_dataset_assets("atomic-ds", [good, oversized])
        assert repo.list_assets(dataset_key="atomic-ds") == []

        # And a clean import still succeeds afterwards on the same session.
        ok = ExposureAsset(
            study_area_id=seeded["area_id"], dataset_key="atomic-ds", asset_id="ok-2",
            asset_type="road", geometry=_from_shape(_Point(92.02, 24.62), srid=4326),
        )
        saved = repo.sync_dataset_assets("atomic-ds", [ok])
        assert [a.asset_id for a in saved] == ["ok-2"]
        assert len(repo.list_assets(dataset_key="atomic-ds")) == 1
