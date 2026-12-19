from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from ...application.service import ReportService
from ...domain.errors import (
    DossierNotFoundError,
    InvalidDossierIdError,
    InvalidReportPathError,
    ReportNotFoundError,
    StorageIntegrityError,
    StorageUnavailableError,
)
from ...infrastructure.security.oauth import Principal
from .security import require_principal


def reports_router(service: ReportService) -> APIRouter:
    router = APIRouter(prefix="/v1/dossiers", tags=["Reports"])

    @router.get("/{dossier_id}/reports/{relative_path:path}")
    async def read_saved_report(
        dossier_id: str,
        relative_path: str,
        principal: Annotated[Principal, Depends(require_principal)],
    ) -> Response:
        try:
            report = await service.read_report(dossier_id, relative_path)
        except (DossierNotFoundError, ReportNotFoundError) as exc:
            raise HTTPException(status_code=404, detail="Report not found.") from exc
        except (InvalidDossierIdError, InvalidReportPathError) as exc:
            raise HTTPException(
                status_code=422, detail="Invalid report identifier or path."
            ) from exc
        except (StorageIntegrityError, StorageUnavailableError) as exc:
            raise HTTPException(status_code=503, detail="Report storage is unavailable.") from exc
        return Response(
            content=report.content.encode("utf-8"),
            media_type="text/markdown; charset=utf-8",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    return router
