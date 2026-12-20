"""Import exposure assets (Feature C) from a GeoJSON file into PostGIS.

Usage (from backend/):
    python -m scripts.import_assets --file assets.geojson --dataset-key hakaluki-assets-v1 \
        --attribution "Source: <authoritative source>, licence <...>" [--url <source url>]

GeoJSON must be EPSG:4326 with properties: asset_id, asset_type
(settlement_polygon|road|bridge|school|health_facility|other), name optional.
Re-importing the same dataset_key+asset_id upserts geometry/metadata.
No asset dataset is bundled with this repository.
"""

import argparse
import json
from pathlib import Path


def main(argv=None):
    parser = argparse.ArgumentParser(description="Import exposure assets from GeoJSON (EPSG:4326).")
    parser.add_argument("--file", required=True, help="GeoJSON FeatureCollection path")
    parser.add_argument("--dataset-key", required=True)
    parser.add_argument("--slug", default=None, help="Study area slug (defaults to DEFAULT_STUDY_AREA_SLUG)")
    parser.add_argument("--attribution", default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument(
        "--replace", action="store_true",
        help="Remove assets of this dataset that are absent from the file (atomic).",
    )
    args = parser.parse_args(argv)

    from app.core.config import get_settings
    from app.core.database import get_session_factory
    from app.services.asset_exposure_service import AssetExposureService

    data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    with get_session_factory()() as db:
        service = AssetExposureService(db)
        result = service.import_assets(
            slug=args.slug or get_settings().default_study_area_slug,
            dataset_key=args.dataset_key,
            geojson=data,
            source_attribution=args.attribution,
            source_url=args.url,
            replace=args.replace,
        )
    print(f"Imported {result.imported} asset(s) into dataset '{result.dataset_key}': {result.asset_ids}")


if __name__ == "__main__":
    main()
