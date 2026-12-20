"""Feature A: flood change detection between two completed analyses.

Validation order (each failure is a distinct, documented error code):
same study area -> both completed -> ML layer available -> temporal order ->
grid compatibility (persisted grid blocks, then raster profiles at load).
Model-version or observation-type differences do not block the comparison
(the inputs are thresholded masks, not raw probabilities) but are recorded
as limitations, per the requirement not to compare incompatible products
silently.

Rasters are loaded through an injectable loader (filesystem by default) so
unit tests run on synthetic arrays without a database or files on disk.
Category layers are recomputed on read from the retained run rasters; only
metrics are persisted (``analysis_comparisons``).
"""

from __future__ import annotations

import logging
from pathlib import Path

import numpy as np

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.geospatial.change import (
    LAYER_KEYS,
    compute_change,
)
from app.geospatial.grid import GridMismatchError
from app.geospatial.vectorize import ensure_multipolygon, mask_to_geometry, simplify_if_large
from app.repositories.analysis import AnalysisRepository
from app.schemas.comparison import ComparisonLayersResponse, ComparisonResponse
from app.services.run_observations import (
    grid_spec_of,
    grids_compatible,
    model_version_of,
    observation_reference,
    observation_type,
)

logger = logging.getLogger("haorwatch")

METHODOLOGY = (
    "Pixel-wise comparison of the thresholded ML flood masks of two completed "
    "analyses on their common analysis grid. Categories: persistent water "
    "(water in both), newly detected water (later water, earlier non-water), "
    "water retreat (earlier water, later non-water), stable non-water, and "
    "unobserved (either observation invalid -- never treated as dry land). "
    "Net change and percent change are computed on jointly observed pixels "
    "only. Masks are the permanent-water-masked ML outputs where that mask "
    "was applied; masking differences between runs are recorded as a "
    "limitation."
)


class RunRaster:
    """Loaded retained rasters for one run."""

    def __init__(self, mask, valid, transform, crs, probability=None):
        self.mask = mask
        self.valid = valid
        self.transform = transform
        self.crs = crs
        self.probability = probability


def default_raster_loader(run_id) -> RunRaster:
    """Load flood_mask + validity from the run directory written by the pipeline."""
    import rasterio

    settings = get_settings()
    run_dir = Path(settings.data_root) / "runs" / str(run_id)
    mask_path = run_dir / "flood_mask.tif"
    if not mask_path.exists():
        raise AppError(
            "COMPARISON_INPUT_UNAVAILABLE",
            "Retained flood-mask raster for a compared run is not available on the server.",
            422,
        )
    with rasterio.open(mask_path) as src:
        mask = src.read(1) > 0.5
        transform, crs = src.transform, src.crs
    # Validity: prefer the preprocessed SAR grid (finite == observed); fall
    # back to the raw S1 export. The flood mask alone cannot distinguish
    # "observed dry" from "unobserved", so a validity source is required.
    valid = None
    for name in ("s1_preprocessed.tif", "s1.tif"):
        path = run_dir / name
        if path.exists():
            with rasterio.open(path) as src:
                data = src.read().astype(np.float32)
            valid = np.isfinite(data).all(axis=0)
            break
    if valid is None:
        raise AppError(
            "COMPARISON_INPUT_UNAVAILABLE",
            "No retained SAR raster from which observation validity can be derived.",
            422,
        )
    probability = None
    prob_path = run_dir / "flood_prob.tif"
    if prob_path.exists():
        with rasterio.open(prob_path) as src:
            probability = src.read(1).astype(np.float32)
    return RunRaster(mask=mask, valid=valid, transform=transform, crs=crs, probability=probability)


def _pixel_area_km2(transform) -> float:
    if abs(transform.a) <= 1 or abs(transform.e) <= 1:
        raise AppError(
            "COMPARISON_GRID_MISMATCH",
            "Run raster is in degree units; area change requires a projected (metre) grid.",
            422,
        )
    return abs(float(transform.a) * float(transform.e)) / 1e6


class ComparisonService:
    def __init__(self, db=None, repo: AnalysisRepository | None = None, raster_loader=None):
        self.repo = repo if repo is not None else AnalysisRepository(db)
        self.raster_loader = raster_loader or default_raster_loader

    # -- public API ---------------------------------------------------------

    def create_comparison(self, earlier_id, later_id) -> ComparisonResponse:
        earlier = self._run(earlier_id)
        later = self._run(later_id)
        self._validate_pair(earlier, later)

        existing = self._existing_pair(earlier.id, later.id)
        if existing is not None and existing.status == "completed":
            return self._to_response(existing, earlier, later)

        e_raster = self.raster_loader(earlier.id)
        l_raster = self.raster_loader(later.id)
        self._validate_raster_grids(earlier, later, e_raster, l_raster)

        result = compute_change(
            e_raster.mask, e_raster.valid, l_raster.mask, l_raster.valid,
            pixel_area_km2=_pixel_area_km2(e_raster.transform),
        )
        limitations = self._limitations(earlier, later)
        metrics = result.metrics()
        config = {
            "methodology": METHODOLOGY,
            "earlier": self._run_snapshot(earlier),
            "later": self._run_snapshot(later),
            "grid": {
                "crs": str(e_raster.crs),
                "transform": list(e_raster.transform)[:6],
                "width": int(e_raster.mask.shape[1]),
                "height": int(e_raster.mask.shape[0]),
                "resolution_m": abs(float(e_raster.transform.a)),
            },
            "limitations": limitations,
            "model_versions": {
                "earlier": model_version_of(earlier),
                "later": model_version_of(later),
            },
        }
        from app.models import AnalysisComparison

        row = AnalysisComparison(
            study_area_id=earlier.study_area_id,
            earlier_run_id=earlier.id,
            later_run_id=later.id,
            status="completed",
            metrics=metrics,
            comparison_config=config,
        )
        saved = self._save(row)
        return self._to_response(saved, earlier, later)

    def get_comparison(self, comparison_id) -> ComparisonResponse:
        row = self._comparison(comparison_id)
        earlier = self._run(row.earlier_run_id, missing_ok=True)
        later = self._run(row.later_run_id, missing_ok=True)
        return self._to_response(row, earlier, later)

    def layers(self, comparison_id) -> ComparisonLayersResponse:
        row = self._comparison(comparison_id)
        earlier = self._run(row.earlier_run_id)
        later = self._run(row.later_run_id)
        e_raster = self.raster_loader(earlier.id)
        l_raster = self.raster_loader(later.id)
        self._validate_raster_grids(earlier, later, e_raster, l_raster)
        result = compute_change(
            e_raster.mask, e_raster.valid, l_raster.mask, l_raster.valid,
            pixel_area_km2=_pixel_area_km2(e_raster.transform),
        )
        from app.geospatial.reprojection import reproject_geometry

        items = []
        for code, layer_key in LAYER_KEYS.items():
            mask = result.codes == code
            geom = mask_to_geometry(mask, e_raster.transform)
            area = result.category_areas_km2.get(layer_key)
            available = geom is not None and not geom.is_empty
            item = {
                "layer_key": layer_key,
                "display_name": layer_key.replace("_", " ").title(),
                "available": bool(available),
                "format": "geojson",
                "area_km2": area,
                "feature_count": 1 if available else None,
                "source_date": None,
                "model_version": None,
                "description": (
                    f"Change category '{layer_key}' between the two compared observations."
                ),
            }
            if available:
                geom_wgs84 = ensure_multipolygon(
                    reproject_geometry(geom, e_raster.crs, "EPSG:4326")
                )
                geom_wgs84 = simplify_if_large(geom_wgs84) if geom_wgs84 is not None else None
                if geom_wgs84 is not None and not geom_wgs84.is_empty:
                    from shapely.geometry import mapping

                    item["geometry"] = mapping(geom_wgs84)
            items.append(item)
        return ComparisonLayersResponse(comparison_id=row.id, layers=items)

    def metrics(self, comparison_id) -> ComparisonResponse:
        return self.get_comparison(comparison_id)

    # -- internals ----------------------------------------------------------

    def _run(self, run_id, missing_ok: bool = False):
        run = self.repo.get(run_id)
        if run is None and not missing_ok:
            raise AppError("ANALYSIS_NOT_FOUND", "Analysis was not found.", 404)
        return run

    def _comparison(self, comparison_id):
        get = getattr(self.repo, "get_comparison", None)
        row = get(comparison_id) if get else None
        if row is None:
            raise AppError("COMPARISON_NOT_FOUND", "Comparison was not found.", 404)
        return row

    def _existing_pair(self, earlier_id, later_id):
        fn = getattr(self.repo, "comparison_for_pair", None)
        return fn(earlier_id, later_id) if fn else None

    def _save(self, row):
        save = getattr(self.repo, "save_comparison", None)
        if save is None:
            raise AppError(
                "COMPARISON_PERSISTENCE_FAILED",
                "Comparison persistence is not available in this deployment.",
                503,
            )
        return save(row)

    def _validate_pair(self, earlier, later) -> None:
        if str(earlier.study_area_id) != str(later.study_area_id):
            raise AppError(
                "COMPARISON_STUDY_AREA_MISMATCH",
                "Compared analyses must belong to the same study area.",
                422,
            )
        for run, label in ((earlier, "earlier"), (later, "later")):
            if run.status != "completed":
                raise AppError(
                    "COMPARISON_RUN_NOT_COMPLETED",
                    f"The {label} analysis is not completed (status: {run.status}).",
                    422,
                )
            layers = self.repo.layers_of(run.id)
            ml = next((l for l in layers if l.layer_key == "ml_flood"), None)
            if ml is None or not ml.available:
                raise AppError(
                    "COMPARISON_LAYER_UNAVAILABLE",
                    f"The {label} analysis has no available ML flood layer to compare.",
                    422,
                )
        e_ref, l_ref = observation_reference(earlier), observation_reference(later)
        if e_ref is not None and l_ref is not None and not (l_ref > e_ref):
            raise AppError(
                "COMPARISON_TEMPORAL_ORDER_INVALID",
                "The later analysis must be observed after the earlier analysis.",
                422,
            )
        e_grid, l_grid = grid_spec_of(earlier), grid_spec_of(later)
        if e_grid is not None and l_grid is not None:
            ok, reason = grids_compatible(e_grid, l_grid)
            if not ok:
                raise AppError(
                    "COMPARISON_GRID_MISMATCH",
                    f"Analysis grids are incompatible: {reason}.",
                    422,
                )

    def _validate_raster_grids(self, earlier, later, e_raster, l_raster) -> None:
        if e_raster.mask.shape != l_raster.mask.shape:
            raise AppError(
                "COMPARISON_GRID_MISMATCH",
                "Retained flood-mask rasters have different dimensions and cannot be "
                "compared pixel-wise without resampling (refusing to resample silently).",
                422,
            )
        if str(e_raster.crs) != str(l_raster.crs):
            raise AppError(
                "COMPARISON_GRID_MISMATCH",
                f"Retained raster CRS differ ({e_raster.crs} vs {l_raster.crs}).",
                422,
            )
        try:
            ta, tb = e_raster.transform, l_raster.transform
            if any(abs(float(getattr(ta, k)) - float(getattr(tb, k))) > 1e-4 for k in "abcdef"):
                raise AppError(
                    "COMPARISON_GRID_MISMATCH",
                    "Retained raster transforms differ; grids are not aligned.",
                    422,
                )
        except GridMismatchError as exc:
            raise AppError("COMPARISON_GRID_MISMATCH", str(exc), 422) from exc

    def _limitations(self, earlier, later) -> list[str]:
        out: list[str] = []
        if model_version_of(earlier) != model_version_of(later):
            out.append(
                "Model versions differ between the two observations "
                f"({model_version_of(earlier)} vs {model_version_of(later)}); thresholded "
                "masks are compared, but score-level differences may reflect the model "
                "change rather than ground change."
            )
        if observation_type(earlier) != observation_type(later):
            out.append(
                "Observation semantics differ "
                f"({observation_type(earlier)} vs {observation_type(later)}); a temporal "
                "composite is not a single-date observation."
            )
        if bool(earlier.permanent_water_mask_applied) != bool(later.permanent_water_mask_applied):
            out.append(
                "Permanent-water masking was applied to only one of the two runs; "
                "persistent-water differences may reflect the mask, not the ground."
            )
        if earlier.validation_status != later.validation_status:
            out.append("Validation status differs between the two runs.")
        return out

    def _run_snapshot(self, run) -> dict:
        return {
            "analysis_id": str(run.id),
            "status": run.status,
            "observation_start": run.observation_start.isoformat() if run.observation_start else None,
            "observation_end": run.observation_end.isoformat() if run.observation_end else None,
            "model_name": run.model_name,
            "model_version": run.model_version,
            "observation_type": observation_type(run),
            "permanent_water_mask_applied": bool(run.permanent_water_mask_applied),
        }

    def _to_response(self, row, earlier, later) -> ComparisonResponse:
        metrics = row.metrics or {}
        config = row.comparison_config or {}
        available = [
            key for key, area in (metrics.get("category_areas_km2") or {}).items()
            if area is not None and float(area) > 0
        ]
        return ComparisonResponse(
            comparison_id=row.id,
            study_area_id=row.study_area_id,
            earlier_analysis_id=row.earlier_run_id,
            later_analysis_id=row.later_run_id,
            status=row.status,
            earlier_observation_end=earlier.observation_end if earlier else None,
            later_observation_end=later.observation_end if later else None,
            earlier_model_version=model_version_of(earlier) if earlier else None,
            later_model_version=model_version_of(later) if later else None,
            earlier_flood_area_km2=metrics.get("earlier_flood_area_km2"),
            later_flood_area_km2=metrics.get("later_flood_area_km2"),
            newly_detected_area_km2=metrics.get("newly_detected_area_km2"),
            retreat_area_km2=metrics.get("retreat_area_km2"),
            persistent_area_km2=metrics.get("persistent_area_km2"),
            net_change_km2=metrics.get("net_change_km2"),
            percent_change=metrics.get("percent_change"),
            jointly_observed_fraction=metrics.get("jointly_observed_fraction"),
            category_areas_km2=metrics.get("category_areas_km2") or {},
            available_layers=available,
            limitations=config.get("limitations") or [],
            methodology=config.get("methodology") or METHODOLOGY,
            grid=config.get("grid"),
            created_at=getattr(row, "created_at", None),
        )
