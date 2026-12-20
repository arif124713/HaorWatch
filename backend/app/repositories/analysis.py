from datetime import datetime, timezone
import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    AnalysisComparison,
    AnalysisLayer,
    AnalysisMetric,
    AnalysisRun,
    AnalysisSummary,
    DatasetAsset,
    Report,
)


class AnalysisRepository:
    def __init__(self, db: Session):
        self.db = db
        # Optional test-only synchronization hook. Called by ``report_of`` after
        # the real lookup completes and before the result is returned. It is
        # ``None`` in production and never changes lookup behaviour; tests inject
        # a callable to coordinate racing callers at the repository boundary.
        self.after_report_lookup = None

    def latest_for_study_area(self, study_area_id: uuid.UUID) -> AnalysisRun | None:
        return self.db.scalars(
            select(AnalysisRun)
            .where(AnalysisRun.study_area_id == study_area_id)
            .order_by(AnalysisRun.created_at.desc())
        ).first()

    def list_for_study_area(
        self, study_area_id: uuid.UUID, limit: int
    ) -> tuple[list[AnalysisRun], int]:
        total = self.db.scalar(
            select(func.count()).select_from(AnalysisRun).where(AnalysisRun.study_area_id == study_area_id)
        )
        items = list(
            self.db.scalars(
                select(AnalysisRun)
                .where(AnalysisRun.study_area_id == study_area_id)
                .order_by(AnalysisRun.created_at.desc())
                .limit(limit)
            )
        )
        return items, int(total or 0)

    def get(self, run_id: uuid.UUID) -> AnalysisRun | None:
        return self.db.scalars(select(AnalysisRun).where(AnalysisRun.id == run_id)).first()

    def summary_of(self, run_id: uuid.UUID) -> AnalysisSummary | None:
        return self.db.scalars(select(AnalysisSummary).where(AnalysisSummary.analysis_run_id == run_id)).first()

    def layers_of(self, run_id: uuid.UUID) -> list[AnalysisLayer]:
        return list(self.db.scalars(select(AnalysisLayer).where(AnalysisLayer.analysis_run_id == run_id)))

    def layer(self, run_id: uuid.UUID, layer_key: str) -> AnalysisLayer | None:
        return self.db.scalars(
            select(AnalysisLayer)
            .where(AnalysisLayer.analysis_run_id == run_id)
            .where(AnalysisLayer.layer_key == layer_key)
        ).first()

    def metrics_of(self, run_id: uuid.UUID) -> list[AnalysisMetric]:
        return list(self.db.scalars(select(AnalysisMetric).where(AnalysisMetric.analysis_run_id == run_id)))

    def report_of(self, run_id: uuid.UUID, language: str) -> Report | None:
        found = self.db.scalars(
            select(Report)
            .where(Report.analysis_run_id == run_id)
            .where(Report.language == language)
            .order_by(Report.created_at.desc())
        ).first()
        hook = self.after_report_lookup
        if hook is not None:
            hook(found)
        return found

    def save_report(self, report: Report) -> Report:
        self.db.add(report)
        self.db.commit()
        self.db.refresh(report)
        return report

    def rollback(self) -> None:
        """Roll back the current transaction so the session stays usable."""
        self.db.rollback()

    def dataset_assets_for(self, study_area_id: uuid.UUID) -> list[DatasetAsset]:
        return list(
            self.db.scalars(select(DatasetAsset).where(DatasetAsset.study_area_id == study_area_id))
        )

    def dataset_asset(self, asset_id: uuid.UUID) -> DatasetAsset | None:
        return self.db.scalars(select(DatasetAsset).where(DatasetAsset.id == asset_id)).first()

    def create_run(self, **fields) -> AnalysisRun:
        run = AnalysisRun(**fields)
        self.db.add(run)
        self.db.commit()
        self.db.refresh(run)
        return run

    def update_run(self, run: AnalysisRun, **fields) -> AnalysisRun:
        for key, value in fields.items():
            setattr(run, key, value)
        self.db.commit()
        self.db.refresh(run)
        return run

    def next_queued_run(self) -> AnalysisRun | None:
        return self.db.scalars(
            select(AnalysisRun).where(AnalysisRun.status == "queued").order_by(AnalysisRun.created_at)
        ).first()

    def upsert_summary(self, summary: AnalysisSummary) -> AnalysisSummary:
        existing = self.summary_of(summary.analysis_run_id)
        if existing is not None:
            self.db.delete(existing)
            self.db.flush()
        self.db.add(summary)
        self.db.commit()
        self.db.refresh(summary)
        return summary

    def upsert_layer(self, layer: AnalysisLayer) -> AnalysisLayer:
        existing = self.layer(layer.analysis_run_id, layer.layer_key)
        if existing is not None:
            self.db.delete(existing)
            self.db.flush()
        self.db.add(layer)
        self.db.commit()
        self.db.refresh(layer)
        return layer

    def replace_metrics(self, run_id: uuid.UUID, metrics: list[AnalysisMetric]) -> list[AnalysisMetric]:
        self.db.execute(delete(AnalysisMetric).where(AnalysisMetric.analysis_run_id == run_id))
        for metric in metrics:
            self.db.add(metric)
        self.db.commit()
        return self.metrics_of(run_id)

    def upsert_dataset_asset(self, asset: DatasetAsset) -> DatasetAsset:
        self.db.add(asset)
        self.db.commit()
        self.db.refresh(asset)
        return asset

    # --- Feature A: persisted change comparisons ---------------------------

    def comparison_for_pair(self, earlier_run_id, later_run_id) -> AnalysisComparison | None:
        return self.db.scalars(
            select(AnalysisComparison).where(
                AnalysisComparison.earlier_run_id == earlier_run_id,
                AnalysisComparison.later_run_id == later_run_id,
            )
        ).first()

    def get_comparison(self, comparison_id) -> AnalysisComparison | None:
        return self.db.scalars(
            select(AnalysisComparison).where(AnalysisComparison.id == comparison_id)
        ).first()

    def save_comparison(self, comparison: AnalysisComparison) -> AnalysisComparison:
        existing = self.comparison_for_pair(comparison.earlier_run_id, comparison.later_run_id)
        if existing is not None:
            return existing
        self.db.add(comparison)
        try:
            self.db.commit()
        except Exception:
            self.db.rollback()
            winner = self.comparison_for_pair(comparison.earlier_run_id, comparison.later_run_id)
            if winner is not None:
                return winner
            raise
        self.db.refresh(comparison)
        return comparison

    def comparison_for_run(self, run_id) -> AnalysisComparison | None:
        """Most recent comparison involving a run (as earlier or later side)."""
        return self.db.scalars(
            select(AnalysisComparison)
            .where(
                (AnalysisComparison.earlier_run_id == run_id)
                | (AnalysisComparison.later_run_id == run_id)
            )
            .order_by(AnalysisComparison.created_at.desc())
        ).first()

    # --- Feature D: historical timeline ------------------------------------

    def timeline_runs(
        self,
        study_area_id,
        *,
        start=None,
        end=None,
        model_version: str | None = None,
        status: str | None = "completed",
        limit: int = 500,
    ) -> list[AnalysisRun]:
        """Runs for the timeline, optionally filtered.

        Date filtering is on the observation window (runs whose observation
        window overlaps [start, end]); a run without observation dates falls
        back to its completion/creation time so it is not silently dropped.
        Observation-type and quality filtering happen in the service, which
        reads them from ``processing_config`` semantics.
        """
        from sqlalchemy import or_

        stmt = select(AnalysisRun).where(AnalysisRun.study_area_id == study_area_id)
        if status:
            stmt = stmt.where(AnalysisRun.status == status)
        if model_version:
            stmt = stmt.where(AnalysisRun.model_version == model_version)
        if start is not None:
            stmt = stmt.where(
                or_(
                    AnalysisRun.observation_end >= start,
                    AnalysisRun.observation_end.is_(None),
                )
            )
        if end is not None:
            stmt = stmt.where(
                or_(
                    AnalysisRun.observation_start <= end,
                    AnalysisRun.observation_start.is_(None),
                )
            )
        stmt = stmt.order_by(AnalysisRun.observation_end.asc(), AnalysisRun.created_at.asc()).limit(limit)
        return list(self.db.scalars(stmt))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
