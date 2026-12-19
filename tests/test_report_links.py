import asyncio

import pytest
from fastapi.testclient import TestClient

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.bootstrap.application import create_app
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.config.settings import Settings
from maf_due_diligence_agent.infrastructure.security.oauth import Principal
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


async def test_local_write_and_listing_return_backend_links(tmp_path):
    service = ReportService(
        LocalReportStore(tmp_path, public_base_url="https://agent.example.test/prefix")
    )
    with execution_scope(ExecutionIdentity("https://issuer.test", "alice")):
        dossier = (await service.initialize_dossier("Company")).dossier_id
        result = await service.write_report(dossier, "deliverables/etude finale.md", "# exact\r\n")
        assert (
            result.url
            == f"https://agent.example.test/prefix/v1/dossiers/{dossier}/reports/deliverables/etude%20finale.md"
        )
        assert (await service.list_reports(dossier)).reports[0].url == result.url
        assert result.as_dict()["url"] == result.url


def test_authenticated_report_endpoint_exact_content_and_identity_isolation(tmp_path):
    app = create_app(
        Settings(_env_file=None, reports_root=tmp_path, auth_enabled=False, skills_enabled=False)
    )
    owner = ExecutionIdentity("https://issuer.test", "alice")

    async def prepare():
        with execution_scope(owner):
            dossier = (await app.state.report_service.initialize_dossier("Company")).dossier_id
            await app.state.report_service.write_report(
                dossier, "deliverables/report.md", "# Exact 🏦\r\n"
            )
            return dossier

    dossier = asyncio.run(prepare())

    async def authenticate(_):
        return Principal(
            subject=owner.subject,
            scopes=frozenset(),
            roles=frozenset(),
            claims={"iss": owner.issuer},
        )

    app.user_middleware[0].kwargs["resource_server"].authenticate = authenticate
    with TestClient(app) as client:
        url = f"/v1/dossiers/{dossier}/reports/deliverables/report.md"
        response = client.get(url)
        assert response.status_code == 200
        assert response.content == "# Exact 🏦\r\n".encode()
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert response.headers["content-type"].startswith("text/markdown")
        assert client.get(f"/v1/dossiers/{dossier}/reports/secret.txt").status_code == 422

        async def foreign(_):
            return Principal(
                subject="bob", scopes=frozenset(), roles=frozenset(), claims={"iss": owner.issuer}
            )

        app.user_middleware[0].kwargs["resource_server"].authenticate = foreign
        assert client.get(url).status_code == 404


def test_report_endpoint_requires_authentication(tmp_path):
    app = create_app(Settings(_env_file=None, reports_root=tmp_path, skills_enabled=False))
    client = TestClient(app)
    response = client.get("/v1/dossiers/abcdefghijklmnop/reports/deliverables/report.md")
    assert response.status_code == 401


@pytest.mark.parametrize(
    "base",
    [
        "https://user:secret@example.test",
        "javascript:alert(1)",
        "https://example.test/#secret",
        "https://example.test/?token=secret",
    ],
)
def test_local_report_urls_reject_unsafe_configuration(tmp_path, base):
    with pytest.raises(ValueError):
        LocalReportStore(tmp_path, public_base_url=base)
