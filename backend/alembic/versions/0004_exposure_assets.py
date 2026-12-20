"""exposure_assets + asset_exposures (Feature C)

Revision ID: 0004_exposure_assets
Revises: 0003_analysis_comparisons
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import geoalchemy2

revision = "0004_exposure_assets"
down_revision = "0003_analysis_comparisons"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "exposure_assets",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "study_area_id",
            sa.Uuid(),
            sa.ForeignKey("study_areas.id", ondelete="SET NULL"),
        ),
        sa.Column("dataset_key", sa.String(80), nullable=False),
        sa.Column("asset_id", sa.String(120), nullable=False),
        sa.Column("asset_type", sa.String(40), nullable=False),
        sa.Column("name", sa.String(200)),
        sa.Column("geometry", geoalchemy2.types.Geometry(geometry_type="GEOMETRY", srid=4326), nullable=False),
        sa.Column("source_attribution", sa.Text()),
        sa.Column("source_url", sa.Text()),
        sa.Column("metadata", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("dataset_key", "asset_id", name="uq_asset_dataset_id"),
    )
    op.create_index("ix_exposure_assets_study_area_id", "exposure_assets", ["study_area_id"])
    op.create_index("ix_exposure_assets_dataset_key", "exposure_assets", ["dataset_key"])
    op.create_index(
        "ix_exposure_assets_geometry_gist", "exposure_assets", ["geometry"],
        postgresql_using="gist",
    )

    op.create_table(
        "asset_exposures",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "analysis_run_id",
            sa.Uuid(),
            sa.ForeignKey("analysis_runs.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "asset_id",
            sa.Uuid(),
            sa.ForeignKey("exposure_assets.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("intersects_detected_water", sa.Boolean()),
        sa.Column("asset_area_km2", sa.Float()),
        sa.Column("area_within_aoi_km2", sa.Float()),
        sa.Column("intersected_area_km2", sa.Float()),
        sa.Column("intersected_fraction", sa.Float()),
        sa.Column("asset_length_km", sa.Float()),
        sa.Column("intersected_length_km", sa.Float()),
        sa.Column("distance_to_detected_water_m", sa.Float()),
        sa.Column("within_aoi", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("method", sa.Text()),
        sa.Column("computed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("analysis_run_id", "asset_id", name="uq_run_asset_exposure"),
    )
    op.create_index("ix_asset_exposures_analysis_run_id", "asset_exposures", ["analysis_run_id"])
    op.create_index("ix_asset_exposures_asset_id", "asset_exposures", ["asset_id"])


def downgrade() -> None:
    op.drop_table("asset_exposures")
    op.drop_table("exposure_assets")
