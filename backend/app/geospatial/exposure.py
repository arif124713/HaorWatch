"""Pure geometric exposure computation for point/line/polygon assets (Feature C).

All areas/lengths are computed in a projected CRS (local UTM); raw degree
math is never used for km2/km. Denominators are explicit: polygonal assets
report their area *within the study-area AOI* when an AOI is supplied, so an
asset mostly outside the observed area cannot produce a misleading exposure
fraction. Intersection with detected water means spatial intersection with
the run's thresholded ML flood extent -- it says nothing about damage.
"""

from __future__ import annotations

from app.geospatial.area import projected_area_km2
from app.geospatial.reprojection import reproject_geometry, utm_epsg_for

ASSET_TYPES = {
    "settlement_polygon",
    "road",
    "bridge",
    "school",
    "health_facility",
    "other",
}

EXPOSURE_METHOD = (
    "Geometric intersection (in local UTM) of the asset geometry with the "
    "run's thresholded ML-detected water extent, clipped to the study-area "
    "AOI when supplied. Intersection indicates potential exposure to detected "
    "water only; it is not evidence of damage."
)


def asset_fingerprint(geometry, asset_type: str) -> str:
    """Hash of the asset state that exposure metrics depend on.

    Covers the exact geometry (WKB) and the asset type (which selects the
    metric family: area vs length vs point). Name/metadata are excluded
    because they do not influence the computed exposure.
    """
    import hashlib

    # ``normalize()`` canonicalises ring/point order so an equivalent geometry
    # round-tripped through PostGIS hashes identically. A residual mismatch can
    # only cause a safe recomputation, never reuse of stale metrics.
    geom = geometry.normalize() if geometry is not None else None
    geom_hex = geom.wkb_hex if geom is not None else ""
    digest = hashlib.sha256()
    digest.update(geom_hex.encode("utf-8"))
    digest.update(b"|")
    digest.update(str(asset_type).encode("utf-8"))
    return digest.hexdigest()


def _projected_length_km(geom, epsg: int) -> float:
    projected = reproject_geometry(geom, "EPSG:4326", f"EPSG:{epsg}")
    return float(projected.length) / 1000.0


def _centroid_epsg(geom) -> int:
    c = geom.centroid
    return utm_epsg_for(c.x, c.y)


def compute_asset_exposure(asset_geom, flood_geom, *, asset_type: str, aoi_geom=None) -> dict:
    """Compute exposure metrics for one asset geometry (all WGS 84 shapely)."""
    if asset_geom is None or asset_geom.is_empty:
        raise ValueError("asset geometry is empty")
    if asset_type not in ASSET_TYPES:
        raise ValueError(f"unknown asset_type {asset_type!r} (expected one of {sorted(ASSET_TYPES)})")

    epsg = _centroid_epsg(asset_geom)
    scoped = asset_geom.intersection(aoi_geom) if aoi_geom is not None else asset_geom
    fully_within_aoi = aoi_geom is None or asset_geom.difference(aoi_geom).is_empty

    kind = asset_geom.geom_type
    result: dict = {
        "geometry_kind": kind,
        "asset_type": asset_type,
        "within_aoi": bool(fully_within_aoi),
        "partially_outside_aoi": bool(aoi_geom is not None and not fully_within_aoi and not scoped.is_empty),
        "observed_in_aoi": bool(aoi_geom is None or not scoped.is_empty),
        "intersects_detected_water": None,
        "asset_area_km2": None,
        "area_within_aoi_km2": None,
        "intersected_area_km2": None,
        "intersected_fraction": None,
        "asset_length_km": None,
        "intersected_length_km": None,
        "intersected_length_fraction": None,
        "distance_to_detected_water_m": None,
        "method": EXPOSURE_METHOD,
    }

    if flood_geom is None or flood_geom.is_empty:
        # No detected-water geometry for this run: intersection is unknown,
        # not false. Areas/lengths of the asset itself are still reported.
        if kind in ("Polygon", "MultiPolygon"):
            result["asset_area_km2"] = round(projected_area_km2(asset_geom, epsg), 6)
            result["area_within_aoi_km2"] = round(projected_area_km2(scoped, epsg), 6) if not scoped.is_empty else 0.0
        elif kind in ("LineString", "MultiLineString"):
            result["asset_length_km"] = round(_projected_length_km(asset_geom, epsg), 6)
        return result

    if kind in ("Polygon", "MultiPolygon"):
        inter = scoped.intersection(flood_geom)
        asset_area = projected_area_km2(asset_geom, epsg)
        within_area = projected_area_km2(scoped, epsg) if not scoped.is_empty else 0.0
        hit_area = projected_area_km2(inter, epsg) if not inter.is_empty else 0.0
        result.update(
            intersects_detected_water=bool(hit_area > 0),
            asset_area_km2=round(asset_area, 6),
            area_within_aoi_km2=round(within_area, 6),
            intersected_area_km2=round(hit_area, 6),
            intersected_fraction=(round(hit_area / within_area, 6) if within_area > 0 else None),
        )
        return result

    if kind in ("LineString", "MultiLineString"):
        inter = scoped.intersection(flood_geom)
        total_len = _projected_length_km(scoped, epsg) if not scoped.is_empty else 0.0
        hit_len = _projected_length_km(inter, epsg) if not inter.is_empty else 0.0
        result.update(
            intersects_detected_water=bool(hit_len > 0),
            asset_length_km=round(_projected_length_km(asset_geom, epsg), 6),
            intersected_length_km=round(hit_len, 6),
            intersected_length_fraction=(round(hit_len / total_len, 6) if total_len > 0 else None),
        )
        return result

    # Points (and multipoints): intersection status + distance only.
    hit = scoped.intersects(flood_geom) if not scoped.is_empty else False
    result["intersects_detected_water"] = bool(hit)
    if not hit and not scoped.is_empty:
        projected_point = reproject_geometry(scoped, "EPSG:4326", f"EPSG:{epsg}")
        projected_flood = reproject_geometry(flood_geom, "EPSG:4326", f"EPSG:{epsg}")
        result["distance_to_detected_water_m"] = round(float(projected_point.distance(projected_flood)), 3)
    return result
