"""admin_regions (Feature E)

Revision ID: 0005_admin_regions
Revises: 0004_exposure_assets
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
import geoalchemy2

revision = "0005_admin_regions"
down_revision = "0004_exposure_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "admin_regions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "study_area_id",
            sa.Uuid(),
            sa.ForeignKey("study_areas.id", ondelete="SET NULL"),
        ),
        sa.Column("dataset_key", sa.String(80), nullable=False),
        sa.Column("region_code", sa.String(80), nullable=False),
        sa.Column("region_name", sa.String(200)),
        sa.Column("admin_level", sa.String(40), nullable=False, server_default="other"),
        sa.Column(
            "geometry",
            geoalchemy2.types.Geometry(geometry_type="MULTIPOLYGON", srid=4326),
            nullable=False,
        ),
        sa.Column("source_attribution", sa.Text()),
        sa.Column("source_url", sa.Text()),
        sa.Column("metadata", postgresql.JSONB()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("dataset_key", "region_code", name="uq_region_dataset_code"),
    )
    op.create_index("ix_admin_regions_study_area_id", "admin_regions", ["study_area_id"])
    op.create_index("ix_admin_regions_dataset_key", "admin_regions", ["dataset_key"])
    op.create_index(
        "ix_admin_regions_geometry_gist", "admin_regions", ["geometry"],
        postgresql_using="gist",
    )


def downgrade() -> None:
    op.drop_table("admin_regions")
