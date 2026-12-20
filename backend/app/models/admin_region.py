import uuid

from geoalchemy2 import Geometry
from sqlalchemy import ForeignKey, String, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class AdminRegion(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Imported administrative boundary polygon (Feature E).

    No Bangladesh boundary dataset is bundled with this repository; regions
    are operator-imported from an authoritative source with attribution
    (``scripts/import_admin_regions.py``). ``dataset_key`` + ``region_code``
    is the natural key.
    """

    __tablename__ = "admin_regions"
    __table_args__ = (
        UniqueConstraint("dataset_key", "region_code", name="uq_region_dataset_code"),
    )

    study_area_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("study_areas.id", ondelete="SET NULL"), index=True
    )
    dataset_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    region_code: Mapped[str] = mapped_column(String(80), nullable=False)
    region_name: Mapped[str | None] = mapped_column(String(200))
    admin_level: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    geometry = mapped_column(Geometry(geometry_type="MULTIPOLYGON", srid=4326), nullable=False)
    source_attribution: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str | None] = mapped_column(Text)
    metadata_json: Mapped[dict] = mapped_column("metadata", JSONB, default=dict)
