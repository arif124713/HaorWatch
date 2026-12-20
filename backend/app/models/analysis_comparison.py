import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, CreatedAtMixin, UUIDPrimaryKeyMixin


class AnalysisComparison(UUIDPrimaryKeyMixin, CreatedAtMixin, Base):
    """Persisted observation-to-observation change comparison (Feature A).

    One row per (earlier_run, later_run) pair. ``metrics`` holds the computed
    change areas/counts; ``comparison_config`` holds provenance (source runs,
    model versions, grid spec, limitations). Raster category layers are
    recomputed on read from the retained run rasters -- only the metrics are
    persisted, so a comparison never forks the raster store.
    """

    __tablename__ = "analysis_comparisons"
    __table_args__ = (
        UniqueConstraint(
            "earlier_run_id", "later_run_id", name="uq_comparison_earlier_later"
        ),
    )

    study_area_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("study_areas.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    earlier_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    later_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("analysis_runs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(24), default="completed", nullable=False)
    metrics: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    comparison_config: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    error_code: Mapped[str | None] = mapped_column(String(80))
    error_message_safe: Mapped[Text | str | None] = mapped_column(Text)
