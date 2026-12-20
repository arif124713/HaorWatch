"""Validated GeoJSON import for user-supplied spatial datasets (Features C/E).

Accepted format: a GeoJSON ``FeatureCollection`` in WGS 84 (EPSG:4326, RFC
7946) -- GeoJSON coordinates are always lon/lat, so no other CRS can be
declared inside the file; files in another CRS must be reprojected to
EPSG:4326 before import. Each feature must carry the required identifier and
attribute properties, a non-empty valid geometry, and coordinates inside
lon/lat ranges. Duplicate identifiers and invalid geometries reject the
whole import (no partial, silently-skipped datasets).

This module contains no project data. Bangladesh administrative boundaries
and asset locations must be supplied by the operator from an authoritative
source with attribution; none are bundled with this repository.
"""

from __future__ import annotations

from shapely.geometry import shape as shp_shape
from shapely.ops import unary_union

ALLOWED_GEOM_TYPES = {
    "Point",
    "MultiPoint",
    "LineString",
    "MultiLineString",
    "Polygon",
    "MultiPolygon",
    "GeometryCollection",
}


class ImportValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors))


def _walk_coords(coords):
    if isinstance(coords, (list, tuple)):
        if coords and all(isinstance(c, (int, float)) and not isinstance(c, bool) for c in coords[:2]):
            yield float(coords[0]), float(coords[1])
            return
        for item in coords:
            yield from _walk_coords(item)


def _coords_in_wgs84(geom) -> bool:
    return all(-180.0 <= lon <= 180.0 and -90.0 <= lat <= 90.0 for lon, lat in _walk_coords(geom))


def parse_feature_collection(
    data: dict,
    *,
    id_property: str,
    required_properties: tuple[str, ...] = (),
    allowed_geom_types: set[str] | None = None,
) -> list[dict]:
    """Validate and parse a FeatureCollection.

    Returns a list of ``{"id", "properties", "geometry"}`` dicts with shapely
    geometries. Raises :class:`ImportValidationError` listing every problem
    found (the import is all-or-nothing).
    """
    errors: list[str] = []
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection":
        raise ImportValidationError(["GeoJSON top level must be a FeatureCollection (EPSG:4326)"])
    features = data.get("features") or []
    if not features:
        raise ImportValidationError(["FeatureCollection contains no features"])

    allowed = allowed_geom_types or ALLOWED_GEOM_TYPES
    seen: dict[str, int] = {}
    parsed: list[dict] = []
    for index, feature in enumerate(features):
        if not isinstance(feature, dict):
            errors.append(f"feature {index}: not a GeoJSON Feature object")
            continue
        props = feature.get("properties") or {}
        if not isinstance(props, dict):
            errors.append(f"feature {index}: properties must be an object")
            continue
        fid = props.get(id_property, feature.get("id"))
        label = str(fid) if fid is not None else f"feature {index}"
        if fid is None or str(fid).strip() == "":
            errors.append(f"feature {index}: missing required identifier property '{id_property}'")
            continue
        fid = str(fid)
        if fid in seen:
            errors.append(f"{label}: duplicate identifier (also feature {seen[fid]})")
        seen[fid] = index
        for req in required_properties:
            if props.get(req) is None or (isinstance(props.get(req), str) and not props[req].strip()):
                errors.append(f"{label}: missing required property '{req}'")
        geom_json = feature.get("geometry")
        if not geom_json:
            errors.append(f"{label}: missing geometry")
            continue
        try:
            geom = shp_shape(geom_json)
        except Exception as exc:  # shapely raises various errors on malformed input
            errors.append(f"{label}: unparseable geometry ({exc})")
            continue
        if geom.is_empty:
            errors.append(f"{label}: empty geometry")
            continue
        if geom.geom_type not in allowed:
            errors.append(
                f"{label}: geometry type {geom.geom_type} not allowed (expected one of {sorted(allowed)})"
            )
            continue
        if not geom.is_valid:
            errors.append(f"{label}: invalid geometry (self-intersecting or malformed)")
            continue
        if not _coords_in_wgs84(geom_json.get("coordinates") if isinstance(geom_json, dict) else None):
            errors.append(f"{label}: coordinates outside WGS 84 lon/lat ranges (CRS must be EPSG:4326)")
            continue
        parsed.append({"id": fid, "properties": dict(props), "geometry": geom})

    if errors:
        raise ImportValidationError(errors)
    return parsed


def union_geometries(geometries) -> object | None:
    """Dissolve same-identifier geometries (e.g. split road segments)."""
    geoms = [g for g in geometries if g is not None and not g.is_empty]
    if not geoms:
        return None
    return unary_union(geoms) if len(geoms) > 1 else geoms[0]
