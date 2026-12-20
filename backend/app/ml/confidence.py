"""Model confidence / uncertainty products derived from U-Net prediction scores.

Terminology (deliberate): the U-Net output is a *prediction score* in [0, 1].
It is **not** a calibrated probability of real-world flood occurrence unless a
calibration study demonstrates that; no such claim is made here. Categories
below describe the score's distance from the configured classification
threshold, which is an honest, reproducible confidence proxy.

Categories form a single partition of valid pixels (code, name):

0 ``unobserved``               -- invalid / nodata on either input
1 ``high_confidence_non_water``-- score <= threshold - band
2 ``low_confidence_non_water`` -- threshold - band < score < threshold
3 ``low_confidence_water``     -- threshold <= score < threshold + band
4 ``intermediate_water``       -- threshold + band <= score < high threshold
5 ``high_confidence_water``    -- score >= high threshold (default 0.9)

Nodata/invalid pixels are never classified as non-water. Finite scores outside
[0, 1] are a contract violation and raise ``ValueError`` rather than being
silently clipped, because they indicate an upstream bug (e.g. logits written
where probabilities were expected).
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

CATEGORY_UNOBSERVED = 0
CATEGORY_HIGH_CONFIDENCE_NON_WATER = 1
CATEGORY_LOW_CONFIDENCE_NON_WATER = 2
CATEGORY_LOW_CONFIDENCE_WATER = 3
CATEGORY_INTERMEDIATE_WATER = 4
CATEGORY_HIGH_CONFIDENCE_WATER = 5

CATEGORY_NAMES = {
    CATEGORY_UNOBSERVED: "unobserved",
    CATEGORY_HIGH_CONFIDENCE_NON_WATER: "high_confidence_non_water",
    CATEGORY_LOW_CONFIDENCE_NON_WATER: "low_confidence_non_water",
    CATEGORY_LOW_CONFIDENCE_WATER: "low_confidence_water",
    CATEGORY_INTERMEDIATE_WATER: "intermediate_water",
    CATEGORY_HIGH_CONFIDENCE_WATER: "high_confidence_water",
}

DEFAULT_LOW_CONFIDENCE_BAND = 0.15
DEFAULT_HIGH_CONFIDENCE_THRESHOLD = 0.9
HISTOGRAM_BINS = 10


def validate_probability_array(probability: np.ndarray, valid: np.ndarray) -> None:
    """Raise if any *valid* finite score lies outside [0, 1].

    Non-finite values at valid pixels are not raised here; they are treated as
    unobserved by :func:`categorize_scores` and counted in the quality block.
    """
    finite_valid = np.asarray(valid, dtype=bool) & np.isfinite(np.asarray(probability, dtype=np.float64))
    if not finite_valid.any():
        return
    values = np.asarray(probability, dtype=np.float64)[finite_valid]
    lo, hi = float(values.min()), float(values.max())
    if lo < 0.0 or hi > 1.0:
        raise ValueError(
            f"U-Net prediction scores must lie in [0, 1]; observed range [{lo}, {hi}]. "
            "Refusing to clip silently -- check that probabilities (not logits) were written."
        )


def categorize_scores(
    probability: np.ndarray,
    valid: np.ndarray,
    threshold: float,
    *,
    low_confidence_band: float = DEFAULT_LOW_CONFIDENCE_BAND,
    high_confidence_threshold: float = DEFAULT_HIGH_CONFIDENCE_THRESHOLD,
) -> np.ndarray:
    """Partition ``probability`` into confidence-category codes (uint8).

    ``threshold`` is the run's configured classification threshold. Scores at
    or above it are water-side categories. Invalid or non-finite pixels are
    ``unobserved`` (0), never non-water.
    """
    if not (0.0 < float(threshold) < 1.0):
        raise ValueError(f"classification threshold must be in (0, 1), got {threshold!r}")
    if low_confidence_band < 0 or high_confidence_threshold <= float(threshold) or high_confidence_threshold > 1.0:
        raise ValueError(
            "low_confidence_band must be >= 0 and high_confidence_threshold must lie in "
            f"(threshold, 1]; got band={low_confidence_band!r}, high={high_confidence_threshold!r}"
        )
    prob = np.asarray(probability, dtype=np.float64)
    observed = np.asarray(valid, dtype=bool) & np.isfinite(prob)
    validate_probability_array(prob, observed)

    thr = float(threshold)
    band = float(low_confidence_band)
    high = float(high_confidence_threshold)

    codes = np.full(prob.shape, CATEGORY_UNOBSERVED, dtype=np.uint8)
    # Order matters: assign from most specific (high) to least, using masks.
    codes[observed & (prob <= thr - band)] = CATEGORY_HIGH_CONFIDENCE_NON_WATER
    codes[observed & (prob > thr - band) & (prob < thr)] = CATEGORY_LOW_CONFIDENCE_NON_WATER
    codes[observed & (prob >= thr) & (prob < thr + band)] = CATEGORY_LOW_CONFIDENCE_WATER
    codes[observed & (prob >= thr + band) & (prob < high)] = CATEGORY_INTERMEDIATE_WATER
    codes[observed & (prob >= high)] = CATEGORY_HIGH_CONFIDENCE_WATER
    return codes


def category_mask(codes: np.ndarray, category: int) -> np.ndarray:
    return np.asarray(codes) == int(category)


def confidence_distribution(probability: np.ndarray, valid: np.ndarray, bins: int = HISTOGRAM_BINS) -> dict:
    """Histogram + summary statistics of prediction scores over valid pixels."""
    prob = np.asarray(probability, dtype=np.float64)
    observed = np.asarray(valid, dtype=bool) & np.isfinite(prob)
    values = prob[observed]
    if values.size == 0:
        return {
            "valid_pixel_count": 0,
            "bins": bins,
            "bin_edges": [round(i / bins, 6) for i in range(bins + 1)],
            "bin_counts": [0] * bins,
            "mean_score": None,
            "median_score": None,
            "min_score": None,
            "max_score": None,
        }
    validate_probability_array(prob, observed)
    counts, edges = np.histogram(values, bins=bins, range=(0.0, 1.0))
    return {
        "valid_pixel_count": int(values.size),
        "bins": bins,
        "bin_edges": [round(float(e), 6) for e in edges],
        "bin_counts": [int(c) for c in counts],
        "mean_score": float(values.mean()),
        "median_score": float(np.median(values)),
        "min_score": float(values.min()),
        "max_score": float(values.max()),
    }


@dataclass(frozen=True)
class ConfidenceSummary:
    threshold: float
    low_confidence_band: float
    high_confidence_threshold: float
    category_areas_km2: dict = field(default_factory=dict)
    category_pixel_counts: dict = field(default_factory=dict)
    valid_pixel_count: int = 0
    unobserved_pixel_count: int = 0
    distribution: dict = field(default_factory=dict)
    terminology_note: str = (
        "Prediction scores are model confidence scores, not calibrated "
        "probabilities of flood occurrence."
    )

    def to_dict(self) -> dict:
        return {
            "threshold": self.threshold,
            "low_confidence_band": self.low_confidence_band,
            "high_confidence_threshold": self.high_confidence_threshold,
            "category_areas_km2": self.category_areas_km2,
            "category_pixel_counts": self.category_pixel_counts,
            "valid_pixel_count": self.valid_pixel_count,
            "unobserved_pixel_count": self.unobserved_pixel_count,
            "distribution": self.distribution,
            "terminology_note": self.terminology_note,
        }


def summarize_confidence(
    probability: np.ndarray,
    valid: np.ndarray,
    threshold: float,
    *,
    pixel_area_km2: float,
    low_confidence_band: float = DEFAULT_LOW_CONFIDENCE_BAND,
    high_confidence_threshold: float = DEFAULT_HIGH_CONFIDENCE_THRESHOLD,
) -> tuple[np.ndarray, ConfidenceSummary]:
    """Return ``(category_codes, summary)`` for a probability raster."""
    if pixel_area_km2 is None or float(pixel_area_km2) <= 0:
        raise ValueError("pixel_area_km2 must be a positive number derived from a projected grid")
    codes = categorize_scores(
        probability, valid, threshold,
        low_confidence_band=low_confidence_band,
        high_confidence_threshold=high_confidence_threshold,
    )
    areas: dict[str, float] = {}
    counts: dict[str, int] = {}
    for code, name in CATEGORY_NAMES.items():
        n = int((codes == code).sum())
        counts[name] = n
        areas[name] = round(n * float(pixel_area_km2), 6)
    summary = ConfidenceSummary(
        threshold=float(threshold),
        low_confidence_band=float(low_confidence_band),
        high_confidence_threshold=float(high_confidence_threshold),
        category_areas_km2=areas,
        category_pixel_counts=counts,
        valid_pixel_count=int((codes != CATEGORY_UNOBSERVED).sum()),
        unobserved_pixel_count=counts.get("unobserved", 0),
        distribution=confidence_distribution(probability, valid),
    )
    return codes, summary


def disagreement_between_masks(
    ml_mask: np.ndarray,
    baseline_mask: np.ndarray,
    valid: np.ndarray,
    *,
    pixel_area_km2: float,
) -> dict:
    """Agreement/disagreement accounting between U-Net and Otsu masks.

    Neither method is assumed correct where they disagree; the disagreement
    area is reported as its own quantity (see ``architecture.md`` staging
    diagnostics: the two methods sit at opposite precision/recall operating
    points, so disagreement is expected and informative, not an error).
    """
    if pixel_area_km2 is None or float(pixel_area_km2) <= 0:
        raise ValueError("pixel_area_km2 must be a positive number derived from a projected grid")
    ml = np.asarray(ml_mask, dtype=bool)
    base = np.asarray(baseline_mask, dtype=bool)
    obs = np.asarray(valid, dtype=bool)
    if not (ml.shape == base.shape == obs.shape):
        raise ValueError(f"mask shapes must match to compute disagreement: ml={ml.shape}, baseline={base.shape}, valid={obs.shape}")

    both_water = obs & ml & base
    ml_only = obs & ml & ~base
    baseline_only = obs & ~ml & base
    both_non_water = obs & ~ml & ~base
    disagree = ml_only | baseline_only
    valid_count = int(obs.sum())
    px = float(pixel_area_km2)

    def area(mask: np.ndarray) -> float:
        return round(int(mask.sum()) * px, 6)

    return {
        "valid_pixel_count": valid_count,
        "both_water_area_km2": area(both_water),
        "ml_only_area_km2": area(ml_only),
        "baseline_only_area_km2": area(baseline_only),
        "both_non_water_area_km2": area(both_non_water),
        "disagreement_area_km2": area(disagree),
        "disagreement_fraction_of_valid": (round(int(disagree.sum()) / valid_count, 6) if valid_count else None),
        "agreement_fraction_of_valid": (round(1.0 - int(disagree.sum()) / valid_count, 6) if valid_count else None),
        "note": (
            "Disagreement does not imply either method is correct; the U-Net and "
            "the Otsu baseline operate at different precision/recall points."
        ),
    }
