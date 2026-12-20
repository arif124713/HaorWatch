"""Shared helpers reading observation semantics off an analysis run.

Used by the comparison, timeline, and (extended) report services so that
"when was this observed, and was it a composite?" is answered in exactly one
place. A run's ``processing_config`` may carry an ``observation`` block
(single/composite semantics recorded by the pipeline); prepared runs carry
``prepared_bundle`` instead. Anything unknown is reported as ``unspecified``
-- never guessed.
"""

from __future__ import annotations

from datetime import datetime


def observation_reference(run) -> datetime | None:
    """The observation timestamp that orders a run in time, or None.

    Only the observation window is a real observation date. Processing
    timestamps (created/completed) are deliberately NOT used as a fallback:
    a run with no observation dates is undated, and callers must surface
    that rather than pretending a processing time was an acquisition date.
    """
    return getattr(run, "observation_end", None) or getattr(run, "observation_start", None)


def observation_type(run) -> str:
    """``single`` / ``temporal_composite`` / ``prepared`` / ``unspecified``."""
    config = getattr(run, "processing_config", None) or {}
    observation = config.get("observation") if isinstance(config, dict) else None
    if isinstance(observation, dict):
        obs_type = observation.get("type")
        if obs_type:
            return str(obs_type)
    if isinstance(config, dict) and config.get("prepared_bundle"):
        return "prepared"
    if isinstance(config, dict) and config.get("execution_mode") == "prepared":
        return "prepared"
    return "unspecified"


def grid_spec_of(run) -> dict | None:
    """The persisted analysis-grid block of a run, if any."""
    config = getattr(run, "processing_config", None) or {}
    if isinstance(config, dict):
        grid = config.get("grid")
        if isinstance(grid, dict) and grid:
            return grid
    return None


def model_version_of(run) -> str | None:
    return getattr(run, "model_version", None)


def grids_compatible(a: dict | None, b: dict | None) -> tuple[bool, str | None]:
    """Compare two persisted grid blocks. Missing blocks are not compatible
    enough to *prove* alignment, but absence alone is handled by the caller
    (raster profiles are checked at load time); here a missing block yields
    ``(False, reason)`` only when the other block exists."""
    if a is None or b is None:
        return False, "grid metadata unavailable for at least one run"
    if str(a.get("crs")) != str(b.get("crs")):
        return False, f"CRS differs ({a.get('crs')} vs {b.get('crs')})"
    if (a.get("width"), a.get("height")) != (b.get("width"), b.get("height")):
        return False, (
            f"grid dimensions differ ({a.get('width')}x{a.get('height')} vs "
            f"{b.get('width')}x{b.get('height')})"
        )
    ta, tb = a.get("transform"), b.get("transform")
    if ta is not None and tb is not None:
        try:
            if len(ta) != 6 or len(tb) != 6 or any(abs(float(x) - float(y)) > 1e-4 for x, y in zip(ta, tb)):
                return False, "affine transform differs"
        except (TypeError, ValueError):
            return False, "affine transform is malformed"
    ra, rb = a.get("resolution_m"), b.get("resolution_m")
    if ra is not None and rb is not None and abs(float(ra) - float(rb)) > 1e-6:
        return False, f"resolution differs ({ra} vs {rb})"
    return True, None
