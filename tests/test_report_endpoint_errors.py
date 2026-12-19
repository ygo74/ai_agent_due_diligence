import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from maf_due_diligence_agent.domain.errors import (
    DossierNotFoundError,
    InvalidDossierIdError,
    InvalidReportPathError,
    ReportNotFoundError,
    StorageIntegrityError,
    StorageUnavailableError,
)
from maf_due_diligence_agent.presentation.http.reports import reports_router
from maf_due_diligence_agent.presentation.http.security import require_principal


@pytest.mark.parametrize(
    "error,status",
    [
        (DossierNotFoundError, 404),
        (ReportNotFoundError, 404),
        (InvalidDossierIdError, 422),
        (InvalidReportPathError, 422),
        (StorageIntegrityError, 503),
        (StorageUnavailableError, 503),
    ],
)
def test_report_endpoint_errors_are_neutral(error, status):
    class Service:
        async def read_report(self, dossier_id, relative_path):
            raise error("sensitive storage diagnostic")

    app = FastAPI()
    app.include_router(reports_router(Service()))
    app.dependency_overrides[require_principal] = lambda: object()
    response = TestClient(app).get("/v1/dossiers/abcdefghijklmnop/reports/deliverables/report.md")
    assert response.status_code == status
    assert "sensitive" not in response.text
