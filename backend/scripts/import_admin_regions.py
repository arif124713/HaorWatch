"""Import administrative regions (Feature E) from a GeoJSON file into PostGIS.

Usage (from backend/):
    python -m scripts.import_admin_regions --file regions.geojson --dataset-key bd-admin-v1 \
        --attribution "Source: <authoritative source>, licence <...>" [--url <source url>]

GeoJSON must be EPSG:4326 polygons with properties: region_code,
region_name (optional), admin_level (division|district|upazila|union|other).
No Bangladesh boundary dataset is bundled with this repository; supply one
from an authoritative source with attribution.
"""

import argparse
import json
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import admin regions from GeoJSON (EPSG:4326).")
    parser.add_argument("--file", required=True, help="GeoJSON FeatureCollection path")
    parser.add_argument("--dataset-key", required=True)
    parser.add_argument("--slug", default=None, help="Study area slug (defaults to DEFAULT_STUDY_AREA_SLUG)")
    parser.add_argument("--attribution", default=None)
    parser.add_argument("--url", default=None)
    args = parser.parse_args(argv)

    from app.core.config import get_settings
    from app.core.database import get_session_factory
    from app.services.admin_region_service import AdminRegionService

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    with get_session_factory()() as db:
        service = AdminRegionService(db)
        result = service.import_regions(
            slug=args.slug or get_settings().default_study_area_slug,
            dataset_key=args.dataset_key,
            geojson=data,
            source_attribution=args.attribution,
            source_url=args.url,
        )
    print(f"Imported {result.imported} region(s) into dataset '{result.dataset_key}': {result.region_codes}")


if __name__ == "__main__":
    main()
