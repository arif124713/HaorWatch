"""asset_exposures.asset_fingerprint: invalidate stale cached exposure results

Exposure rows are cached per (analysis_run_id, asset_id). If an asset's
geometry or type changes after the row was written, the cached metrics would
be silently stale. The fingerprint column stores a hash of the asset state
the row was computed from; a NULL (legacy row) or mismatched fingerprint
forces recomputation. Nullable so existing rows remain readable.

Revision ID: 0006_asset_exposure_fingerprint
Revises: 0005_admin_regions
Create Date: 2026-12-21
"""

from alembic import op
import sqlalchemy as sa

revision = "0006_asset_exposure_fingerprint"
down_revision = "0005_admin_regions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("asset_exposures", sa.Column("asset_fingerprint", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("asset_exposures", "asset_fingerprint")
