import uuid

from fastapi import APIRouter, Depends, Response
from fastapi.responses import JSONResponse

from app.api.deps import get_report_service
from app.schemas.report import ReportResponse
from app.services.report_service import ReportService

router = APIRouter()


@router.get("/analyses/{analysis_id}/reports/{language}", response_model=ReportResponse)
def analysis_report(
    analysis_id: uuid.UUID, language: str, service: ReportService = Depends(get_report_service)
):
    return service.get_report(analysis_id, language)


@router.get("/analyses/{analysis_id}/reports/{language}/json")
def analysis_report_json(analysis_id: uuid.UUID, language: str, service: ReportService = Depends(get_report_service)):
    """Machine-readable report: narrative plus the persisted structured snapshot."""
    return JSONResponse(content=service.get_report_structured(analysis_id, language))


@router.get("/analyses/{analysis_id}/reports/{language}/pdf")
def analysis_report_pdf(analysis_id: uuid.UUID, language: str, service: ReportService = Depends(get_report_service)):
    """Downloadable PDF of the persisted report (English; Bangla needs a Bengali font)."""
    pdf = service.render_report_pdf(analysis_id, language)
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="haorwatch-report-{language}.pdf"'},
    )
