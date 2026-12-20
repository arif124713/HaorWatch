"""Observation-to-observation flood change detection (pure array logic).

Two completed analyses of the same study area are compared pixel-wise.
Categories form a partition of the common grid (code, name):

0 ``unobserved``           -- either observation invalid/unobserved (never "dry")
1 ``persistent_water``     -- detected water in both observations
2 ``newly_detected_water`` -- non-water earlier, detected water later
3 ``water_retreat``        -- detected water earlier, non-water later
4 ``stable_non_water``     -- non-water in both observations

Alignment contract: both masks must already share the authoritative analysis
grid (see ``app.geospatial.grid``). Callers validate CRS/transform/dimensions
before calling; this module additionally refuses shape mismatches rather than
broadcasting or truncating. Nodata is never classified as dry land: a pixel
invalid in either observation is ``unobserved``.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from app.geospatial.grid import GridMismatchError

CATEGORY_UNOBSERVED = 0
CATEGORY_PERSISTENT_WATER = 1
CATEGORY_NEWLY_DETECTED_WATER = 2
CATEGORY_WATER_RETREAT = 3
CATEGORY_STABLE_NON_WATER = 4

class NoOverlapError(ValueError):
    """Raised when the two observations share no valid observed pixel.

    A change result over zero jointly observed pixels would be an area of
    nothing misinterpreted as 'no change'; it is refused explicitly instead.
    """


CATEGORY_NAMES = {
    CATEGORY_UNOBSERVED: "unobserved",
    CATEGORY_PERSISTENT_WATER: "persistent_water",
    CATEGORY_NEWLY_DETECTED_WATER: "newly_detected_water",
    CATEGORY_WATER_RETREAT: "water_retreat",
    CATEGORY_STABLE_NON_WATER: "stable_non_water",
}

# Human-readable layer keys used by the comparison API (subset with polygons).
LAYER_KEYS = {
    CATEGORY_PERSISTENT_WATER: "persistent_water",
    CATEGORY_NEWLY_DETECTED_WATER: "newly_detected_water",
    CATEGORY_WATER_RETREAT: "water_retreat",
    CATEGORY_UNOBSERVED: "unobserved",
    CATEGORY_STABLE_NON_WATER: "stable_non_water",
}


def categorize_change(
    earlier_mask: np.ndarray,
    earlier_valid: np.ndarray,
    later_mask: np.ndarray,
    later_valid: np.ndarray,
) -> np.ndarray:
    """Return change-category codes (uint8) for two aligned binary masks."""
    earlier = np.asarray(earlier_mask, dtype=bool)
    later = np.asarray(later_mask, dtype=bool)
    e_valid = np.asarray(earlier_valid, dtype=bool)
    l_valid = np.asarray(later_valid, dtype=bool)
    shapes = {earlier.shape, later.shape, e_valid.shape, l_valid.shape}
    if len(shapes) != 1:
        raise GridMismatchError(
            "Change detection requires identically shaped aligned masks; got "
            f"earlier={earlier.shape}, later={later.shape}, "
            f"earlier_valid={e_valid.shape}, later_valid={l_valid.shape}."
        )
    observed = e_valid & l_valid
    codes = np.full(earlier.shape, CATEGORY_UNOBSERVED, dtype=np.uint8)
    codes[observed & earlier & later] = CATEGORY_PERSISTENT_WATER
    codes[observed & ~earlier & later] = CATEGORY_NEWLY_DETECTED_WATER
    codes[observed & earlier & ~later] = CATEGORY_WATER_RETREAT
    codes[observed & ~earlier & ~later] = CATEGORY_STABLE_NON_WATER
    return codes


@dataclass(frozen=True)
class ChangeResult:
    codes: np.ndarray
    pixel_area_km2: float
    category_areas_km2: dict = field(default_factory=dict)
    category_pixel_counts: dict = field(default_factory=dict)
    earlier_flood_area_km2: float | None = None
    later_flood_area_km2: float | None = None
    newly_detected_area_km2: float | None = None
    retreat_area_km2: float | None = None
    persistent_area_km2: float | None = None
    net_change_km2: float | None = None
    percent_change: float | None = None
    jointly_observed_pixel_count: int = 0
    unobserved_pixel_count: int = 0
    jointly_observed_fraction: float | None = None

    def metrics(self) -> dict:
        return {
            "earlier_flood_area_km2": self.earlier_flood_area_km2,
            "later_flood_area_km2": self.later_flood_area_km2,
            "newly_detected_area_km2": self.newly_detected_area_km2,
            "retreat_area_km2": self.retreat_area_km2,
            "persistent_area_km2": self.persistent_area_km2,
            "net_change_km2": self.net_change_km2,
            "percent_change": self.percent_change,
            "category_areas_km2": self.category_areas_km2,
            "category_pixel_counts": self.category_pixel_counts,
            "jointly_observed_pixel_count": self.jointly_observed_pixel_count,
            "unobserved_pixel_count": self.unobserved_pixel_count,
            "jointly_observed_fraction": self.jointly_observed_fraction,
            "definitions": {
                "newly_detected_water": "later water AND earlier non-water (both observed)",
                "water_retreat": "earlier water AND later non-water (both observed)",
                "persistent_water": "detected water in both observations (both observed)",
                "unobserved": "either observation invalid/unobserved; never treated as dry land",
            },
        }


def compute_change(
    earlier_mask: np.ndarray,
    earlier_valid: np.ndarray,
    later_mask: np.ndarray,
    later_valid: np.ndarray,
    *,
    pixel_area_km2: float,
) -> ChangeResult:
    """Compute change categories and area metrics from aligned masks."""
    if pixel_area_km2 is None or float(pixel_area_km2) <= 0:
        raise ValueError("pixel_area_km2 must be a positive number derived from a projected grid")
    codes = categorize_change(earlier_mask, earlier_valid, later_mask, later_valid)
    px = float(pixel_area_km2)

    observed = np.asarray(earlier_valid, dtype=bool) & np.asarray(later_valid, dtype=bool)
    if not observed.any():
        raise NoOverlapError(
            "The two observations share no jointly observed valid pixel; "
            "no change result can be computed."
        )

    areas: dict[str, float] = {}
    counts: dict[str, int] = {}
    for code, name in CATEGORY_NAMES.items():
        n = int((codes == code).sum())
        counts[name] = n
        areas[name] = round(n * px, 6)

    earlier = np.asarray(earlier_mask, dtype=bool)
    later = np.asarray(later_mask, dtype=bool)
    e_valid = np.asarray(earlier_valid, dtype=bool)
    l_valid = np.asarray(later_valid, dtype=bool)

    earlier_area = round(float((earlier & e_valid).sum()) * px, 6)
    later_area = round(float((later & l_valid).sum()) * px, 6)
    newly = areas["newly_detected_water"]
    retreat = areas["water_retreat"]
    persistent = areas["persistent_water"]
    # Net change is defined on jointly observed pixels only, so that differing
    # validity footprints cannot masquerade as flood change.
    later_observed_area = round(float((later & observed).sum()) * px, 6)
    earlier_observed_area = round(float((earlier & observed).sum()) * px, 6)
    net = round(later_observed_area - earlier_observed_area, 6)
    percent = round(net / earlier_observed_area * 100.0, 4) if earlier_observed_area > 0 else None

    total = int(codes.size)
    jointly = int(observed.sum())
    return ChangeResult(
        codes=codes,
        pixel_area_km2=px,
        category_areas_km2=areas,
        category_pixel_counts=counts,
        earlier_flood_area_km2=earlier_area,
        later_flood_area_km2=later_area,
        newly_detected_area_km2=newly,
        retreat_area_km2=retreat,
        persistent_area_km2=persistent,
        net_change_km2=net,
        percent_change=percent,
        jointly_observed_pixel_count=jointly,
        unobserved_pixel_count=int(total - jointly),
        jointly_observed_fraction=(round(jointly / total, 6) if total else None),
    )
