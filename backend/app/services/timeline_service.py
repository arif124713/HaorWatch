"""Feature D: historical observation timeline over persisted analyses.

Only real persisted runs are reported. Gaps are listed explicitly; nothing
is interpolated between acquisitions, and runs with different observation
semantics (single / temporal composite / prepared) are flagged rather than
silently mixed into one series.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.repositories.analysis import AnalysisRepository
from app.repositories.study_area import StudyAreaRepository
from app.schemas.analysis import dec_to_float
from app.schemas.timeline import (
    HistorySummaryResponse,
    MonthlySummary,
    TimelineGap,
    TimelinePoint,
    TimelineResponse,
)
from app.services.run_observations import observation_reference, observation_type

ALLOWED_QUALITY_STATUSES = ("observed", "unobserved", "coverage_unknown", "no_summary")


def _quality_status(run, summary) -> str:
    if summary is None:
        return "no_summary"
    valid = getattr(summary, "valid_pixel_count", None)
    if valid is None:
        return "coverage_unknown"
    if int(valid) == 0:
        return "unobserved"
    return "observed"


class TimelineService:
    def __init__(self, db=None, repo: AnalysisRepository | None = None, area_repo=None):
        self.repo = repo if repo is not None else AnalysisRepository(db)
        self.area_repo = area_repo if area_repo is not None else StudyAreaRepository(db)

    def timeline(
        self,
        slug: str,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        model_version: str | None = None,
        observation_type_filter: str | None = None,
        quality_status: str | None = None,
        limit: int = 500,
    ) -> TimelineResponse:
        if quality_status is not None and quality_status not in ALLOWED_QUALITY_STATUSES:
            raise AppError(
                "INVALID_QUALITY_STATUS",
                f"quality_status must be one of {', '.join(ALLOWED_QUALITY_STATUSES)}.",
                422,
            )
        area = self._area(slug)
        runs = self._runs(area.id, start=start, end=end, model_version=model_version, limit=limit)
        points = [self._point(run) for run in runs]
        if observation_type_filter:
            points = [p for p in points if p.observation_type == observation_type_filter]
        if quality_status:
            points = [p for p in points if p.quality_status == quality_status]
        points.sort(key=lambda p: (p.observation_reference is None, p.observation_reference))

        types = sorted({p.observation_type for p in points})
        gaps = self._gaps(points)
        # Undated runs sort last but are not "latest": take the newest real
        # observation timestamp among dated points.
        dated_refs = [p.observation_reference for p in points if p.observation_reference is not None]
        latest = max(dated_refs) if dated_refs else None
        freshness = None
        is_stale = False
        if latest is not None:
            ref = latest if latest.tzinfo else latest.replace(tzinfo=timezone.utc)
            freshness = round((datetime.now(timezone.utc) - ref).total_seconds() / 86400.0, 3)
            is_stale = freshness > float(get_settings().stale_after_days)
        warnings: list[str] = []
        if len(types) > 1:
            warnings.append(
                "Mixed observation types in this series ("
                + ", ".join(types)
                + "); do not read the series as a single consistent observation semantics."
            )
        if len(points) < 2:
            warnings.append("Fewer than two observations; no trend can be derived.")
        return TimelineResponse(
            study_area_slug=slug,
            points=points,
            observation_count=len(points),
            mixed_observation_types=len(types) > 1,
            observation_types=types,
            gaps=gaps,
            max_gap_days=max((g.gap_days for g in gaps), default=None),
            latest_observation_reference=latest,
            freshness_days=freshness,
            is_stale=is_stale,
            warnings=warnings,
        )

    def history_summary(self, slug: str, *, limit: int = 500) -> HistorySummaryResponse:
        timeline = self.timeline(slug, limit=limit)
        points = timeline.points
        monthly: dict[str, list[TimelinePoint]] = {}
        for p in points:
            if p.observation_reference is None:
                continue
            monthly.setdefault(p.observation_reference.strftime("%Y-%m"), []).append(p)

        def mean_of(values):
            vals = [v for v in values if v is not None]
            return round(sum(vals) / len(vals), 4) if vals else None

        return HistorySummaryResponse(
            study_area_slug=slug,
            observation_count=len(points),
            first_observation_reference=points[0].observation_reference if points else None,
            latest_observation_reference=timeline.latest_observation_reference,
            freshness_days=timeline.freshness_days,
            is_stale=timeline.is_stale,
            observation_type_counts=dict(Counter(p.observation_type for p in points)),
            model_version_counts=dict(
                Counter(p.model_version or "unspecified" for p in points)
            ),
            quality_status_counts=dict(Counter(p.quality_status for p in points)),
            gaps=timeline.gaps,
            max_gap_days=timeline.max_gap_days,
            monthly=[
                MonthlySummary(
                    month=month,
                    observation_count=len(items),
                    mean_detected_flood_area_km2=mean_of(
                        [p.detected_flood_area_km2 for p in items]
                    ),
                    mean_potentially_exposed_agricultural_area_km2=mean_of(
                        [p.potentially_exposed_agricultural_area_km2 for p in items]
                    ),
                )
                for month, items in sorted(monthly.items())
            ],
            warnings=timeline.warnings,
        )

    # -- internals ----------------------------------------------------------

    def _area(self, slug: str):
        area = self.area_repo.get_by_slug(slug)
        if area is None:
            raise AppError("STUDY_AREA_NOT_FOUND", "Study area was not found.", 404)
        return area

    def _runs(self, area_id, *, start, end, model_version, limit):
        fn = getattr(self.repo, "timeline_runs", None)
        if fn is None:
            raise AppError("TIMELINE_UNAVAILABLE", "Timeline queries are not available.", 503)
        return fn(area_id, start=start, end=end, model_version=model_version, limit=limit)

    def _point(self, run) -> TimelinePoint:
        summary = None
        summary_of = getattr(self.repo, "summary_of", None)
        if summary_of is not None:
            summary = summary_of(run.id)
        warnings: list[str] = []
        if observation_reference(run) is None:
            warnings.append("no_observation_dates")
        if summary is None:
            warnings.append("no_summary_persisted")
        if run.model_version is None:
            warnings.append("no_ml_model_output")
        if not run.permanent_water_mask_applied:
            warnings.append("permanent_water_mask_not_applied")
        if run.validation_status == "not_available":
            warnings.append("no_validation_reference")
        return TimelinePoint(
            analysis_id=run.id,
            status=run.status,
            observation_start=run.observation_start,
            observation_end=run.observation_end,
            observation_reference=observation_reference(run),
            observation_type=observation_type(run),
            model_version=run.model_version,
            validation_status=run.validation_status,
            permanent_water_mask_applied=bool(run.permanent_water_mask_applied),
            detected_flood_area_km2=dec_to_float(getattr(summary, "detected_flood_area_km2", None)) if summary else None,
            baseline_flood_area_km2=dec_to_float(getattr(summary, "baseline_flood_area_km2", None)) if summary else None,
            potentially_exposed_agricultural_area_km2=dec_to_float(
                getattr(summary, "potentially_exposed_agricultural_area_km2", None)
            ) if summary else None,
            valid_pixel_count=getattr(summary, "valid_pixel_count", None) if summary else None,
            nodata_pixel_count=getattr(summary, "nodata_pixel_count", None) if summary else None,
            quality_status=_quality_status(run, summary),
            warnings=warnings,
        )

    @staticmethod
    def _gaps(points: list[TimelinePoint]) -> list[TimelineGap]:
        gaps = []
        for prev, cur in zip(points, points[1:]):
            a, b = prev.observation_reference, cur.observation_reference
            if a is None or b is None:
                continue
            gaps.append(
                TimelineGap(
                    from_analysis_id=prev.analysis_id,
                    to_analysis_id=cur.analysis_id,
                    gap_days=round((b - a).total_seconds() / 86400.0, 3),
                )
            )
        return gaps
