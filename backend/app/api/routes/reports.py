from __future__ import annotations

from datetime import datetime, timezone
import io
from fastapi import APIRouter, Depends
from fastapi.responses import Response, StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.schemas.schemas import ReportFilterRequest, ReportPreviewOut
from app.services.excel_report_service import build_excel_report
from app.services.pdf_report_service import build_pdf_report
from app.services.report_data_service import fetch_report_data, get_report_preview

router = APIRouter(prefix="/reports", tags=["Reports & Export"])


@router.post("/preview", response_model=ReportPreviewOut)
def preview_report(payload: ReportFilterRequest, db: Session = Depends(get_db)):
    """Génère l'aperçu synthétique du contenu à exporter selon les filtres sélectionnés."""
    return get_report_preview(db, payload)


@router.post("/pdf")
def generate_pdf_report(payload: ReportFilterRequest, db: Session = Depends(get_db)):
    """Génère et télécharge un rapport PDF professionnel multipage basé sur les données réelles Neon."""
    data = fetch_report_data(db, payload)
    pdf_bytes = build_pdf_report(data)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"rapport_ecommerce_{ts}.pdf"

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.post("/excel")
def generate_excel_report(payload: ReportFilterRequest, db: Session = Depends(get_db)):
    """Génère et télécharge un classeur Excel professionnel .xlsx contenant 11 feuilles structurées."""
    data = fetch_report_data(db, payload)
    excel_bytes = build_excel_report(data)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"rapport_ecommerce_{ts}.xlsx"

    return Response(
        content=excel_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )
