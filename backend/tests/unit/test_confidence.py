"""Feature B: confidence categories, bounds, nodata and disagreement accounting."""

import numpy as np
import pytest

from app.ml.confidence import (
    CATEGORY_HIGH_CONFIDENCE_NON_WATER,
    CATEGORY_HIGH_CONFIDENCE_WATER,
    CATEGORY_INTERMEDIATE_WATER,
    CATEGORY_LOW_CONFIDENCE_NON_WATER,
    CATEGORY_LOW_CONFIDENCE_WATER,
    CATEGORY_UNOBSERVED,
    categorize_scores,
    confidence_distribution,
    disagreement_between_masks,
    summarize_confidence,
    validate_probability_array,
)


def _prob():
    # thr=0.4, band=0.15, high=0.9
    return np.array([
        [0.05, 0.30, 0.35, 0.40],
        [0.50, 0.70, 0.95, np.nan],
    ], dtype=np.float32)


def test_categories_partition_valid_pixels():
    codes = categorize_scores(_prob(), np.ones((2, 4), dtype=bool), 0.4)
    assert codes[0, 0] == CATEGORY_HIGH_CONFIDENCE_NON_WATER
    assert codes[0, 1] == CATEGORY_LOW_CONFIDENCE_NON_WATER
    assert codes[0, 2] == CATEGORY_LOW_CONFIDENCE_NON_WATER
    assert codes[0, 3] == CATEGORY_LOW_CONFIDENCE_WATER
    assert codes[1, 0] == CATEGORY_LOW_CONFIDENCE_WATER
    assert codes[1, 1] == CATEGORY_INTERMEDIATE_WATER
    assert codes[1, 2] == CATEGORY_HIGH_CONFIDENCE_WATER


def test_nan_at_valid_pixel_is_unobserved_not_non_water():
    codes = categorize_scores(_prob(), np.ones((2, 4), dtype=bool), 0.4)
    assert codes[1, 3] == CATEGORY_UNOBSERVED


def test_invalid_mask_pixels_are_unobserved_even_with_scores():
    valid = np.array([[True, True, True, True], [True, True, True, False]])
    codes = categorize_scores(_prob(), valid, 0.4)
    assert codes[1, 3] == CATEGORY_UNOBSERVED
    prob = np.array([[0.99, 0.01]])
    codes = categorize_scores(prob, np.array([[False, False]]), 0.4)
    assert (codes == CATEGORY_UNOBSERVED).all()


def test_inf_score_is_unobserved():
    prob = np.array([[np.inf, 0.2]], dtype=np.float32)
    codes = categorize_scores(prob, np.ones((1, 2), dtype=bool), 0.4)
    assert codes[0, 0] == CATEGORY_UNOBSERVED


def test_out_of_range_finite_scores_raise():
    with pytest.raises(ValueError):
        validate_probability_array(np.array([[1.2]]), np.array([[True]]))
    with pytest.raises(ValueError):
        categorize_scores(np.array([[-0.1]]), np.array([[True]]), 0.4)
    with pytest.raises(ValueError):
        categorize_scores(np.array([[2.0]]), np.array([[True]]), 0.4)


def test_out_of_range_at_invalid_pixel_does_not_raise():
    # Invalid pixels are excluded before the bounds contract is applied.
    prob = np.array([[2.0, 0.5]], dtype=np.float32)
    codes = categorize_scores(prob, np.array([[False, True]]), 0.4)
    assert codes[0, 0] == CATEGORY_UNOBSERVED


@pytest.mark.parametrize("threshold", [0.0, 1.0, -0.1, 1.5])
def test_invalid_threshold_rejected(threshold):
    with pytest.raises(ValueError):
        categorize_scores(_prob(), np.ones((2, 4), dtype=bool), threshold)


def test_summarize_confidence_areas_and_counts():
    codes, summary = summarize_confidence(
        _prob(), np.ones((2, 4), dtype=bool), 0.4, pixel_area_km2=0.0001
    )
    d = summary.to_dict()
    assert d["valid_pixel_count"] == 7
    assert d["unobserved_pixel_count"] == 1
    assert d["category_pixel_counts"]["high_confidence_water"] == 1
    assert d["category_areas_km2"]["high_confidence_water"] == pytest.approx(0.0001)
    assert d["distribution"]["valid_pixel_count"] == 7
    assert sum(d["distribution"]["bin_counts"]) == 7
    assert "not calibrated" in d["terminology_note"]
    assert codes.shape == (2, 4)


def test_summarize_rejects_nonpositive_pixel_area():
    with pytest.raises(ValueError):
        summarize_confidence(_prob(), np.ones((2, 4), dtype=bool), 0.4, pixel_area_km2=0)


def test_distribution_empty_valid_is_null_stats_not_zero():
    dist = confidence_distribution(np.full((2, 2), np.nan, dtype=np.float32), np.zeros((2, 2), dtype=bool))
    assert dist["valid_pixel_count"] == 0
    assert dist["mean_score"] is None
    assert dist["bin_counts"] == [0] * 10


def test_disagreement_accounting():
    ml = np.array([[True, True, False, False]])
    base = np.array([[True, False, True, False]])
    valid = np.ones((1, 4), dtype=bool)
    out = disagreement_between_masks(ml, base, valid, pixel_area_km2=0.0001)
    assert out["both_water_area_km2"] == pytest.approx(0.0001)
    assert out["ml_only_area_km2"] == pytest.approx(0.0001)
    assert out["baseline_only_area_km2"] == pytest.approx(0.0001)
    assert out["both_non_water_area_km2"] == pytest.approx(0.0001)
    assert out["disagreement_area_km2"] == pytest.approx(0.0002)
    assert out["disagreement_fraction_of_valid"] == pytest.approx(0.5)


def test_disagreement_excludes_invalid_and_handles_zero_denominator():
    ml = np.array([[True, True]])
    base = np.array([[True, False]])
    valid = np.array([[False, False]])
    out = disagreement_between_masks(ml, base, valid, pixel_area_km2=0.0001)
    assert out["valid_pixel_count"] == 0
    assert out["disagreement_fraction_of_valid"] is None
    assert out["disagreement_area_km2"] == 0.0


def test_disagreement_shape_mismatch_raises():
    with pytest.raises(ValueError):
        disagreement_between_masks(
            np.ones((2, 2), dtype=bool), np.ones((3, 3), dtype=bool),
            np.ones((2, 2), dtype=bool), pixel_area_km2=0.0001,
        )
