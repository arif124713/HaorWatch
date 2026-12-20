import json
import logging
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.integrations.llm_client import LLMClient
from app.repositories.analysis import AnalysisRepository, utcnow
from app.schemas.report import ReportResponse

logger = logging.getLogger("haorwatch")

# Prompt version recorded in every report snapshot (Feature F). Bump when the
# LLM prompt changes so generated narratives remain attributable; generated
# text is phrasing only and is never scientific evidence.
PROMPT_VERSION = "haorwatch-report-v2"

METHODOLOGY_NOTE = (
    "Methodology: Sentinel-1 SAR (VV/VH, declared units) aligned to a common "
    "10 m UTM analysis grid; U-Net flood segmentation compared against an "
    "independent Otsu baseline; JRC permanent-water masking where available; "
    "flood extent intersected with ESA WorldCover mapped cropland (class 40) "
    "for potential-exposure estimation. See the methodology/sources endpoints "
    "for per-run provenance."
)

UNAVAILABLE_BN = "পাওয়া যায়নি"
UNAVAILABLE_EN = "Not available"

CAVEATS_BN = [
    "এই ফলাফল সম্ভাব্য কৃষিজমির সংস্পর্শ নির্দেশ করে; নিশ্চিত ফসলের ক্ষতি নয়।",
    "এটি বাস্তব সময়ের বন্যা সতর্কতা বা পূর্বাভাস নয়।",
]
CAVEATS_EN = [
    "These results indicate potentially exposed agricultural area; this is not confirmed crop damage.",
    "This is not a real-time flood warning or forecast.",
]

VALIDATION_NOTE_BN = "এই ফলাফলের কোনো স্বতন্ত্র বাহ্যিক যাচাই পাওয়া যায়নি।"
VALIDATION_NOTE_EN = "No independent external validation was available for these results."


class ReportService:
    def __init__(self, db=None, repo: AnalysisRepository | None = None, llm: LLMClient | None = None):
        self.repo = repo if repo is not None else AnalysisRepository(db)
        self.llm = llm if llm is not None else LLMClient(get_settings())

    def get_report(self, analysis_id, language: str) -> ReportResponse:
        if language not in ("bn", "en"):
            raise AppError("UNSUPPORTED_LANGUAGE", "Supported languages are bn and en.", 422)
        run = self.repo.get(analysis_id)
        if run is None:
            raise AppError("ANALYSIS_NOT_FOUND", "Analysis was not found.", 404)
        existing = self.repo.report_of(run.id, language)
        if existing is not None:
            return self._to_response(existing, run)
        row = self._generate(run, language)
        try:
            saved = self.repo.save_report(row) or row
        except IntegrityError:
            # Another request won the race and inserted the same
            # (analysis_run_id, language) first. The failed transaction must be
            # rolled back before the session can be reused, then we return the
            # report the winning request persisted.
            self.repo.rollback()
            winner = self.repo.report_of(run.id, language)
            if winner is None:
                logger.exception(
                    "report persistence conflict for run %s (%s) but no existing report found",
                    run.id, language,
                )
                raise AppError(
                    "REPORT_PERSISTENCE_FAILED",
                    "Report could not be persisted; please retry.",
                    500,
                )
            return self._to_response(winner, run)
        except Exception:
            # Unexpected persistence failure must not be reported as success.
            self.repo.rollback()
            logger.exception("report persistence failed for run %s (%s)", run.id, language)
            raise AppError(
                "REPORT_PERSISTENCE_FAILED",
                "Report could not be persisted; please retry.",
                500,
            )
        return self._to_response(saved, run)

    def _generate(self, run, language: str):
        snapshot = self._snapshot(run)
        body = None
        method = "template"
        if self.llm.enabled:
            text = self.llm.generate(self._prompt(snapshot, language))
            if text:
                body = text
                method = "llm"
        if body is None:
            body = self._template_body(snapshot, language)
            method = "template"
        from app.models import Report

        return Report(
            analysis_run_id=run.id,
            language=language,
            generation_method=method,
            status="completed",
            title=self._title(language),
            body=body,
            source_snapshot={"snapshot": snapshot, "generated_at": datetime.now(timezone.utc).isoformat()},
        )

    def get_report_structured(self, analysis_id, language: str) -> dict:
        """Machine-readable report: narrative/caveats plus the exact snapshot.

        Factual values live in ``structured_data`` (the persisted snapshot);
        the body is phrasing built from those values only.
        """
        report = self.get_report(analysis_id, language)
        return {
            "analysis_id": str(report.analysis_id),
            "language": report.language,
            "generation_method": report.generation_method,
            "status": report.status,
            "title": report.title,
            "body": report.body,
            "created_at": report.created_at.isoformat() if report.created_at else None,
            "data_as_of": report.data_as_of.isoformat() if report.data_as_of else None,
            "caveats": report.caveats,
            "structured_data": report.structured_data,
            "prompt_version": PROMPT_VERSION,
        }

    def render_report_pdf(self, analysis_id, language: str) -> bytes:
        """Render the (persisted) report as PDF. Bangla needs a Bengali font.

        The dependency-free renderer uses a Latin-1 built-in font, so a
        Bangla report raises a documented 503 instead of corrupted output.
        """
        report = self.get_report(analysis_id, language)
        from app.services.report_pdf import render_text_pdf

        try:
            return render_text_pdf(report.title, report.body.splitlines() + ["", *report.caveats])
        except UnicodeEncodeError as exc:
            raise AppError(
                "PDF_FONT_UNAVAILABLE",
                "PDF rendering requires a Bengali-capable font for Bangla reports; "
                "use the JSON report endpoint, or configure a Bangla font toolchain.",
                503,
            ) from exc

    def _snapshot(self, run) -> dict:
        summary = self.repo.summary_of(run.id)
        config = getattr(run, "processing_config", None) or {}
        if not isinstance(config, dict):
            config = {}
        summary_meta = getattr(summary, "summary_metadata", None) or {}
        if not isinstance(summary_meta, dict):
            summary_meta = {}
        ml_config = config.get("ml") if isinstance(config.get("ml"), dict) else {}
        valid_px = getattr(summary, "valid_pixel_count", None) if summary else None
        nodata_px = getattr(summary, "nodata_pixel_count", None) if summary else None
        total_px = (int(valid_px) + int(nodata_px)) if valid_px is not None and nodata_px is not None else None
        from app.services.run_observations import observation_type as _obs_type

        snapshot = {
            "study_area_name": run.study_area.name if run.study_area else None,
            "analysis_id": str(run.id),
            "status": run.status,
            "observation_start": run.observation_start.isoformat() if run.observation_start else None,
            "observation_end": run.observation_end.isoformat() if run.observation_end else None,
            "completed_at": run.completed_at.isoformat() if run.completed_at else None,
            "model_name": run.model_name,
            "model_version": run.model_version,
            "baseline_method": run.baseline_method,
            "permanent_water_mask_applied": run.permanent_water_mask_applied,
            "permanent_water_threshold": float(run.permanent_water_threshold)
            if run.permanent_water_threshold is not None
            else None,
            "validation_status": run.validation_status,
            "study_area_km2": float(summary.study_area_km2) if summary and summary.study_area_km2 is not None else None,
            "detected_flood_area_km2": float(summary.detected_flood_area_km2)
            if summary and summary.detected_flood_area_km2 is not None
            else None,
            "baseline_flood_area_km2": float(summary.baseline_flood_area_km2)
            if summary and summary.baseline_flood_area_km2 is not None
            else None,
            "mapped_agricultural_area_km2": float(summary.mapped_agricultural_area_km2)
            if summary and summary.mapped_agricultural_area_km2 is not None
            else None,
            "potentially_exposed_agricultural_area_km2": float(
                summary.potentially_exposed_agricultural_area_km2
            )
            if summary and summary.potentially_exposed_agricultural_area_km2 is not None
            else None,
            "potentially_exposed_agricultural_share_percent": float(
                summary.potentially_exposed_agricultural_share_percent
            )
            if summary and summary.potentially_exposed_agricultural_share_percent is not None
            else None,
            # Feature F extension: semantics, coverage, provenance, confidence,
            # comparison and infrastructure blocks (all null/absent when the
            # run does not carry them -- never invented).
            "observation": config.get("observation"),
            "observation_type": _obs_type(run),
            "valid_pixel_count": int(valid_px) if valid_px is not None else None,
            "nodata_pixel_count": int(nodata_px) if nodata_px is not None else None,
            "valid_fraction": round(int(valid_px) / total_px, 6) if total_px else None,
            "model_checkpoint_sha256": ml_config.get("checkpoint_sha256"),
            "model_probability_threshold": ml_config.get("probability_threshold"),
            "available_layers": self._available_layers(run),
            "confidence_summary": summary_meta.get("confidence_summary") or ml_config.get("confidence_summary"),
            "model_baseline_disagreement": summary_meta.get("model_baseline_disagreement")
            or ml_config.get("disagreement_summary"),
            "comparison": self._comparison_snapshot(run),
            "infrastructure_exposure": self._infrastructure_snapshot(run),
            "generation": {
                "prompt_version": PROMPT_VERSION,
                "llm_model": getattr(getattr(self.llm, "settings", None), "gemini_model", None)
                if getattr(self.llm, "enabled", False) else None,
                "note": "Generated text is phrasing of the structured values only; "
                        "it is not scientific evidence.",
            },
            "methodology": METHODOLOGY_NOTE,
        }
        return snapshot

    def _available_layers(self, run) -> list[str] | None:
        fn = getattr(self.repo, "layers_of", None)
        if fn is None:
            return None
        try:
            return [layer.layer_key for layer in fn(run.id) if getattr(layer, "available", False)]
        except Exception:  # noqa: BLE001 - snapshot enrichment must not break reports
            return None

    def _comparison_snapshot(self, run) -> dict | None:
        fn = getattr(self.repo, "comparison_for_run", None)
        if fn is None:
            return None
        try:
            row = fn(run.id)
        except Exception:  # noqa: BLE001
            return None
        if row is None:
            return None
        metrics = getattr(row, "metrics", None) or {}
        return {
            "comparison_id": str(row.id),
            "earlier_analysis_id": str(row.earlier_run_id),
            "later_analysis_id": str(row.later_run_id),
            "newly_detected_area_km2": metrics.get("newly_detected_area_km2"),
            "retreat_area_km2": metrics.get("retreat_area_km2"),
            "persistent_area_km2": metrics.get("persistent_area_km2"),
            "net_change_km2": metrics.get("net_change_km2"),
            "percent_change": metrics.get("percent_change"),
        }

    def _infrastructure_snapshot(self, run) -> dict | None:
        db = getattr(self.repo, "db", None)
        if db is None:
            return None
        try:
            from app.repositories.exposure import ExposureRepository

            summary = ExposureRepository(db).exposure_summary_for_run(run.id)
        except Exception:  # noqa: BLE001
            return None
        return summary if summary and summary.get("asset_count") else None

    def _extra_lines(self, s: dict, language: str) -> list[str]:
        """Optional report sections (Feature F). Lines are added only when the
        underlying stored values exist, so an all-null run gains no numbers."""
        lines: list[str] = []
        bn = language == "bn"
        obs_type = s.get("observation_type")
        if obs_type and obs_type != "unspecified":
            lines.append(
                f"পর্যবেক্ষণ ধরন: {obs_type}।" if bn else f"Observation type: {obs_type}."
            )
        if s.get("valid_pixel_count") is not None:
            lines.append(
                (f"পর্যবেক্ষণ কভারেজ: বৈধ পিক্সেল {s['valid_pixel_count']}টি।"
                 if bn else f"Observation coverage: {s['valid_pixel_count']} valid pixels.")
            )
        conf = s.get("confidence_summary") or {}
        areas = conf.get("category_areas_km2") or {}
        if conf and areas.get("high_confidence_water") is not None:
            self._fmt_km2_bn(areas["high_confidence_water"])  # validate numeric shape
            lines.append(
                (f"উচ্চ-আস্থা সনাক্ত পানি (মডেল স্কোর): {self._fmt_km2_bn(areas['high_confidence_water'])}।"
                 if bn else
                 f"High-confidence detected water (model score): {self._fmt_km2_en(areas['high_confidence_water'])}.")
            )
        dis = s.get("model_baseline_disagreement") or {}
        if dis and dis.get("disagreement_area_km2") is not None:
            lines.append(
                (f"মডেল/বেসলাইন মতবিরোধ এলাকা: {self._fmt_km2_bn(dis['disagreement_area_km2'])}।"
                 if bn else
                 f"Model/baseline disagreement area: {self._fmt_km2_en(dis['disagreement_area_km2'])}.")
            )
        comp = s.get("comparison") or {}
        if comp and comp.get("newly_detected_area_km2") is not None:
            lines.append(
                (f"পরিবর্তন বিশ্লেষণ: নতুন সনাক্ত {self._fmt_km2_bn(comp['newly_detected_area_km2'])}, "
                 f"সরে গেছে {self._fmt_km2_bn(comp.get('retreat_area_km2'))}।"
                 if bn else
                 f"Change analysis: newly detected {self._fmt_km2_en(comp['newly_detected_area_km2'])}, "
                 f"retreat {self._fmt_km2_en(comp.get('retreat_area_km2'))}.")
            )
        infra = s.get("infrastructure_exposure") or {}
        if infra and infra.get("asset_count"):
            lines.append(
                (f"অবকাঠামো সংস্পর্শ: {infra['asset_count']}টি সম্পদের মধ্যে {infra.get('intersected_count')}টিতে সনাক্ত পানির ছেদ।"
                 if bn else
                 f"Infrastructure exposure: {infra.get('intersected_count')} of {infra['asset_count']} assets intersect detected water.")
            )
        return lines

    def _title(self, language: str) -> str:
        if language == "bn":
            return "হাওর এলাকার বন্যা ও কৃষিজমির সম্ভাব্য ঝুঁকি"
        return "Flood and potential agricultural exposure in the haor area"

    def _template_body(self, snapshot: dict, language: str) -> str:
        if language == "bn":
            return self._template_body_bn(snapshot)
        return self._template_body_en(snapshot)

    def _template_body_bn(self, s: dict) -> str:
        area_name = s.get("study_area_name") or "নির্বাচিত হাওর এলাকা"
        lines = [
            f"এই রিপোর্টটি {area_name} এলাকার জন্য সংরক্ষিত বিশ্লেষণ ফলাফল থেকে তৈরি।",
            f"পর্যবেক্ষণ সময়কাল: {self._fmt_period(s, 'bn')}",
            f"সনাক্তকৃত বন্যা এলাকা (এমএল মডেল): {self._fmt_km2_bn(s.get('detected_flood_area_km2'))}।",
            f"বেসলাইন পদ্ধতিতে সনাক্তকৃত বন্যা এলাকা: {self._fmt_km2_bn(s.get('baseline_flood_area_km2'))}।",
            f"ম্যাপকৃত কৃষি এলাকা: {self._fmt_km2_bn(s.get('mapped_agricultural_area_km2'))}।",
            f"সম্ভাব্য কৃষি সংস্পর্শ এলাকা: {self._fmt_km2_bn(s.get('potentially_exposed_agricultural_area_km2'))} "
            f"(কৃষি এলাকার {self._fmt_pct_bn(s.get('potentially_exposed_agricultural_share_percent'))})।",
            f"মডেল: {s.get('model_name') or 'উপলব্ধ নয়'}, সংস্করণ: {s.get('model_version') or UNAVAILABLE_BN}।",
            f"স্থায়ী পানির মাস্ক: {'প্রয়োগ করা হয়েছে' if s.get('permanent_water_mask_applied') else 'প্রয়োগ করা হয়নি'}।",
        ]
        lines.extend(self._extra_lines(s, "bn"))
        if s.get("validation_status") == "not_available":
            lines.append(VALIDATION_NOTE_BN)
        return "\n".join(lines)

    def _template_body_en(self, s: dict) -> str:
        area_name = s.get("study_area_name") or "the selected haor area"
        lines = [
            f"This report is generated from stored analysis results for {area_name}.",
            f"Observation period: {self._fmt_period(s, 'en')}.",
            f"Detected flood extent (ML model): {self._fmt_km2_en(s.get('detected_flood_area_km2'))}.",
            f"Detected flood extent (baseline): {self._fmt_km2_en(s.get('baseline_flood_area_km2'))}.",
            f"Mapped agricultural area: {self._fmt_km2_en(s.get('mapped_agricultural_area_km2'))}.",
            f"Potentially exposed agricultural area: {self._fmt_km2_en(s.get('potentially_exposed_agricultural_area_km2'))} "
            f"({self._fmt_pct_en(s.get('potentially_exposed_agricultural_share_percent'))} of mapped agricultural area).",
            f"Model: {s.get('model_name') or UNAVAILABLE_EN}, version: {s.get('model_version') or UNAVAILABLE_EN}.",
            f"Permanent water mask: {'applied' if s.get('permanent_water_mask_applied') else 'not applied'}.",
        ]
        lines.extend(self._extra_lines(s, "en"))
        if s.get("validation_status") == "not_available":
            lines.append(VALIDATION_NOTE_EN)
        return "\n".join(lines)

    def _fmt_period(self, s: dict, language: str) -> str:
        start = s.get("observation_start")
        end = s.get("observation_end")
        if start and end:
            return f"{str(start)[:10]} to {str(end)[:10]}"
        if start or end:
            return str(start or end)[:10]
        return UNAVAILABLE_BN if language == "bn" else UNAVAILABLE_EN

    def _fmt_km2_bn(self, value) -> str:
        if value is None:
            return UNAVAILABLE_BN
        return f"{value:,.2f} বর্গ কিলোমিটার"

    def _fmt_km2_en(self, value) -> str:
        if value is None:
            return UNAVAILABLE_EN
        return f"{value:,.2f} km2"

    def _fmt_pct_bn(self, value) -> str:
        if value is None:
            return UNAVAILABLE_BN
        return f"{value:,.2f}%"

    def _fmt_pct_en(self, value) -> str:
        if value is None:
            return UNAVAILABLE_EN
        return f"{value:,.2f}%"

    def _prompt(self, snapshot: dict, language: str) -> str:
        lang_name = "Bangla (বাংলা)" if language == "bn" else "English"
        return (
            "You write short flood-monitoring report summaries. "
            "Use ONLY the numbers in the JSON below; never invent, estimate, or forecast any value. "
            "Never claim confirmed crop damage, real-time warnings, or predictions. "
            "Describe agricultural overlap as potentially exposed agricultural area. "
            "If a value is null, say it is not available. Keep it under 200 words. "
            f"Prompt version: {PROMPT_VERSION}. Separate facts from interpretation; "
            "interpretation must be clearly hedged and must not add values.\n"
            f"Write the report in {lang_name}.\n\nData:\n{json.dumps(snapshot, ensure_ascii=False)}"
        )

    def _caveats(self, language: str, run) -> list[str]:
        caveats = list(CAVEATS_BN if language == "bn" else CAVEATS_EN)
        if run.validation_status == "not_available":
            caveats.append(VALIDATION_NOTE_BN if language == "bn" else VALIDATION_NOTE_EN)
        return caveats

    def _to_response(self, row, run) -> ReportResponse:
        return ReportResponse(
            analysis_id=row.analysis_run_id,
            language=row.language,
            generation_method=row.generation_method,
            status=row.status,
            title=row.title,
            body=row.body,
            created_at=row.created_at or datetime.now(timezone.utc),
            data_as_of=run.completed_at or run.observation_end,
            caveats=self._caveats(row.language, run),
            structured_data=self._structured_of(row),
        )

    @staticmethod
    def _structured_of(row) -> dict | None:
        snapshot = getattr(row, "source_snapshot", None) or {}
        if isinstance(snapshot, dict):
            inner = snapshot.get("snapshot")
            if isinstance(inner, dict):
                return inner
        return None
