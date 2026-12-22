import numpy as np

# Validation categories are deliberately distinct. Never promote a weaker
# category to a stronger one (e.g. a Sentinel-2 optical proxy is not an
# independent external reference).
VALIDATION_CATEGORIES = {
    "operator_annotated": "Operator-annotated reference validation",
    "operator_annotated_positive_only": "Operator-annotated reference (positive-only; partial)",
    "proxy_validated": "Optical satellite proxy comparison",
    "external_reference_checked": "Independent external reference validation",
    "internal_test_only": "Internal held-out test evaluation",
    "not_available": "No validation reference available",
    "externally_validated": "Independent external reference validation",
}


def confusion_counts(pred: np.ndarray, label: np.ndarray, valid: np.ndarray) -> dict:
    """Confusion counts treating every valid pixel as an annotated binary label.

    ``label`` must be a complete binary reference (True = positive/water,
    False = negative/background). Callers whose annotations are positive-only
    must not use this function for full binary metrics; use
    :func:`annotated_confusion_counts` instead.
    """
    pred_flat = pred[valid].astype(bool)
    label_flat = label[valid].astype(bool)
    tp = int(np.logical_and(pred_flat, label_flat).sum())
    fp = int(np.logical_and(pred_flat, ~label_flat).sum())
    tn = int(np.logical_and(~pred_flat, ~label_flat).sum())
    fn = int(np.logical_and(~pred_flat, label_flat).sum())
    return {"true_positive": tp, "false_positive": fp, "true_negative": tn, "false_negative": fn}


def annotation_positive_agreement(
    pred: np.ndarray,
    positive: np.ndarray,
    valid: np.ndarray,
) -> dict:
    """Metrics for **positive-only** annotations, evaluated over annotated pixels.

    Only pixels inside the positive annotation polygons contribute: TP and FN are
    counted there; unannotated valid pixels are excluded entirely and are **not**
    treated as background (so no false negatives/true negatives are fabricated
    from them). Because no negative class is annotated, precision/recall/F1/IoU
    here are *positive-class agreement*, not full binary classification accuracy,
    and ``false_positive``/``true_negative`` are reported as 0 by construction.
    """
    in_valid = valid.astype(bool)
    pos = positive.astype(bool) & in_valid
    pred_b = pred.astype(bool)
    tp = int(np.logical_and(pred_b, pos).sum())
    fn = int(np.logical_and(~pred_b, pos).sum())
    counts = {
        "true_positive": tp,
        "false_positive": 0,
        "true_negative": 0,
        "false_negative": fn,
        "annotated_pixel_count": tp + fn,
        "unannotated_valid_pixel_count": int((in_valid & ~positive.astype(bool)).sum()),
    }
    metrics = classification_metrics(counts)
    return {**metrics, **counts}


def annotated_confusion_counts(
    pred: np.ndarray,
    positive: np.ndarray,
    negative: np.ndarray,
    valid: np.ndarray,
) -> dict:
    """Confusion counts restricted to explicitly annotated pixels only.

    ``positive`` marks labelled pools/flood pixels and ``negative`` marks
    labelled non-flood (background) pixels. Any pixel that is neither positive
    nor negative is treated as *unannotated* and excluded from the confusion
    matrix entirely, so it can never be silently counted as true negative (which
    would deflate false positives). ``valid`` excludes nodata/invalid pixels.

    Returns TP/FP/TN/FN plus ``annotated_pixel_count`` and
    ``unannotated_valid_pixel_count`` for honest reporting of evaluated coverage.
    """
    in_valid = valid.astype(bool)
    pos = positive.astype(bool) & in_valid & ~negative.astype(bool)
    neg = negative.astype(bool) & in_valid & ~positive.astype(bool)
    pred_b = pred.astype(bool)

    tp = int(np.logical_and(pred_b, pos).sum())
    fn = int(np.logical_and(~pred_b, pos).sum())
    fp = int(np.logical_and(pred_b, neg).sum())
    tn = int(np.logical_and(~pred_b, neg).sum())
    unannotated = int((in_valid & ~positive.astype(bool) & ~negative.astype(bool)).sum())
    return {
        "true_positive": tp,
        "false_positive": fp,
        "true_negative": tn,
        "false_negative": fn,
        "annotated_pixel_count": tp + fp + tn + fn,
        "unannotated_valid_pixel_count": unannotated,
    }


def classification_metrics(counts: dict) -> dict:
    tp = counts.get("true_positive", 0)
    fp = counts.get("false_positive", 0)
    fn = counts.get("false_negative", 0)
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1_denominator = 2 * tp + fp + fn
    f1 = 2 * tp / f1_denominator if f1_denominator > 0 else None
    iou_denominator = tp + fp + fn
    iou = tp / iou_denominator if iou_denominator > 0 else None
    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "iou": iou,
    }


def is_full_binary_evaluation(counts: dict) -> bool:
    """True only when both positive and negative classes were annotated.

    Precision/F1/IoU over positive-only annotations cannot expose false
    positives outside the drawn polygons, so results are not a full binary
    classification validation.
    """
    return counts.get("true_negative", 0) + counts.get("false_positive", 0) > 0 and (
        counts.get("true_positive", 0) + counts.get("false_negative", 0) > 0
    )


def evaluate_mask(pred: np.ndarray, label: np.ndarray, valid: np.ndarray) -> dict:
    counts = confusion_counts(pred, label, valid)
    metrics = classification_metrics(counts)
    return {
        **metrics,
        **counts,
        "test_pixel_count": int(valid.sum()),
    }


def merge_confusion(total: dict, counts: dict) -> dict:
    for key in ("true_positive", "false_positive", "true_negative", "false_negative"):
        total[key] = total.get(key, 0) + counts.get(key, 0)
    return total


def metrics_rows_from_bundle(bundle_dir, run_id, test_dataset_asset_id=None):
    """Build ``AnalysisMetric`` rows from a bundle's ``metrics_eval.json``.

    Only the Sen1Floods11 held-out shape (top-level ``unet`` /
    ``otsu_baseline`` aggregates, as in bundles 0.1.0–0.3.0) is converted;
    other shapes return ``[]`` so no metric is ever fabricated from an
    incompatible file. Returns ``(rows, meta)`` where meta carries the
    validation status/notes to record on the run.
    """
    import json
    from datetime import datetime as _dt
    from pathlib import Path as _Path

    from app.models import AnalysisMetric

    path = _Path(bundle_dir) / "metrics_eval.json"
    if not path.exists():
        return [], {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - a corrupt metrics file must not fail a run
        return [], {}
    if not isinstance(data, dict) or not isinstance(data.get("unet"), dict):
        return [], {}

    evaluated_at = None
    raw_when = data.get("evaluated_at_utc") or data.get("evaluated_at")
    if isinstance(raw_when, str):
        try:
            evaluated_at = _dt.fromisoformat(raw_when.replace("Z", "+00:00"))
        except ValueError:
            evaluated_at = None

    limitations = data.get("limitations") or []
    notes = "; ".join(str(x) for x in limitations) if limitations else None
    split_strategy = data.get("split_strategy")

    rows = []
    for method_key, method_name, blob_key in (
        ("custom_ml", "Custom ML Model", "unet"),
        ("otsu_baseline", "Otsu SAR Thresholding", "otsu_baseline"),
    ):
        blob = data.get(blob_key)
        if not isinstance(blob, dict):
            continue
        rows.append(AnalysisMetric(
            analysis_run_id=run_id,
            method_key=method_key,
            method_name=method_name,
            precision_score=blob.get("precision"),
            recall_score=blob.get("recall"),
            f1_score=blob.get("f1"),
            iou_score=blob.get("iou"),
            true_positive=blob.get("true_positive"),
            false_positive=blob.get("false_positive"),
            true_negative=blob.get("true_negative"),
            false_negative=blob.get("false_negative"),
            test_pixel_count=blob.get("test_pixel_count"),
            test_dataset_asset_id=test_dataset_asset_id,
            split_strategy=split_strategy,
            evaluated_at=evaluated_at,
            notes=notes,
        ))
    if not rows:
        return [], {}
    meta = {
        "validation_status": "internal_test_only",
        "validation_note": (
            "Held-out Sen1Floods11 evaluation from the model bundle "
            f"(test_dataset={data.get('test_dataset') or data.get('test_dataset_name') or 'sen1floods11'}"
            f", split={split_strategy or 'unspecified'}). Internal held-out testing only; "
            "no independent external validation."
        ),
        "test_dataset_name": data.get("test_dataset"),
    }
    return rows, meta
