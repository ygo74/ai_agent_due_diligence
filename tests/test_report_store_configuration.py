from unittest.mock import AsyncMock

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from maf_due_diligence_agent.bootstrap import application, report_store
from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.domain.errors import StorageUnavailableError
from maf_due_diligence_agent.infrastructure.storage.confluence_store import ConfluenceReportStore
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


def configuration(**overrides):
    values = dict(
        _env_file=None,
        auth_enabled=False,
        skills_enabled=False,
        report_store="confluence",
        confluence_mcp_url="https://storage.example.test/mcp",
        confluence_space_key="BANK",
        confluence_parent_page_id="1",
    )
    return Settings(**(values | overrides))


@pytest.mark.parametrize(
    "overrides",
    [
        {"report_store": "unknown"},
        {"confluence_mcp_url": ""},
        {"confluence_mcp_url": "http://storage.example.test/mcp"},
        {"confluence_mcp_url": "https://user:password@example.test/mcp"},
        {"confluence_mcp_url": "https://example.test/mcp#fragment"},
        {"confluence_mcp_url": "http://localhost:9000/mcp", "environment": "production"},
        {"confluence_space_key": " "},
        {"confluence_parent_page_id": "page title"},
        {"max_report_bytes": 20, "max_dossier_bytes": 10},
        {"confluence_mcp_timeout_seconds": 0},
        {"confluence_mcp_max_result_bytes": 0},
    ],
)
def test_configuration_rejects_invalid_selected_backend(overrides):
    with pytest.raises(ValidationError):
        configuration(**overrides)


def test_local_backend_does_not_require_confluence_configuration(tmp_path, monkeypatch):
    settings = configuration(
        report_store="local",
        confluence_mcp_url="",
        confluence_space_key="",
        confluence_parent_page_id="",
        reports_root=tmp_path / "local",
    )
    monkeypatch.setattr(
        report_store, "AtlassianMCPClient", lambda *a, **kw: pytest.fail("connected")
    )
    app = application.create_app(settings)
    assert isinstance(app.state.report_store, LocalReportStore)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200


def test_configuration_selects_confluence_from_env_file(tmp_path):
    env = tmp_path / "synthetic.env"
    env.write_text(
        "REPORT_STORE=confluence\nCONFLUENCE_MCP_URL=http://localhost:9000/mcp\n"
        "CONFLUENCE_SPACE_KEY=BANK\nCONFLUENCE_PARENT_PAGE_ID=1\n"
        "CONFLUENCE_MCP_TOKEN=synthetic-token\n",
        encoding="utf-8",
    )
    settings = Settings(_env_file=env)
    assert settings.report_store == "confluence"
    assert settings.confluence_parent_page_id == "1"
    assert "synthetic-token" not in repr(settings)


@pytest.mark.parametrize("fail", ["none", "storage", "research", "root"])
def test_bootstrap_uses_dedicated_storage_and_cleans_up_without_local_fallback(
    tmp_path,
    monkeypatch,
    fail,
):
    connector = AsyncMock()
    connector.call.return_value = {
        "metadata": {"id": "1", "title": "Dossiers", "space": {"key": "BANK"}},
    }
    if fail == "storage":
        connector.connect.side_effect = StorageUnavailableError("synthetic startup failure")
    if fail == "root":
        connector.call.return_value = None
    monkeypatch.setattr(report_store, "AtlassianMCPClient", lambda *args, **kw: connector)
    root = tmp_path / "must-not-exist"
    app = application.create_app(configuration(reports_root=root))
    assert isinstance(app.state.report_store, ConfluenceReportStore)
    assert not root.exists()
    if fail == "research":
        monkeypatch.setattr(
            app.state.research,
            "connect",
            AsyncMock(side_effect=StorageUnavailableError("synthetic research failure")),
        )
    if fail == "none":
        for _ in range(2):
            with TestClient(app) as client:
                assert client.get("/health").status_code == 200
        assert connector.connect.await_count == 2
        assert connector.close.await_count == 2
    else:
        with pytest.raises(StorageUnavailableError), TestClient(app):
            pytest.fail("startup silently succeeded")
        assert connector.close.await_count >= 1
    assert not root.exists()
