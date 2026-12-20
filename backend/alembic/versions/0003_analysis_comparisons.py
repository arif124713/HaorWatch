"""analysis_comparisons: persisted flood change comparisons (Feature A)

Revision ID: 0003_analysis_comparisons
Revises: 0002_report_run_language_unique
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_analysis_comparisons"
down_revision = "0002_report_run_language_unique"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "analysis_comparisons",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "study_area_id",
            sa.Uuid(),
            sa.ForeignKey("study_areas.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "earlier_run_id",
            sa.Uuid(),
            sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "later_run_id",
            sa.Uuid(),
            sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="completed"),
        sa.Column("metrics", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'")),
        sa.Column(
            "comparison_config", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'")
        ),
        sa.Column("error_code", sa.String(80)),
        sa.Column("error_message_safe", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "earlier_run_id", "later_run_id", name="uq_comparison_earlier_later"
        ),
    )
    op.create_index("ix_analysis_comparisons_study_area_id", "analysis_comparisons", ["study_area_id"])
    op.create_index("ix_analysis_comparisons_earlier_run_id", "analysis_comparisons", ["earlier_run_id"])
    op.create_index("ix_analysis_comparisons_later_run_id", "analysis_comparisons", ["later_run_id"])


def downgrade() -> None:
    op.drop_table("analysis_comparisons")
