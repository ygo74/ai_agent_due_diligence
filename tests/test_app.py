from pathlib import Path

from fastapi.testclient import TestClient

from maf_due_diligence_agent.app import create_app
from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.instructions import load_instructions
from maf_due_diligence_agent.security import _token_roles, _token_scopes


def _settings(**overrides: object) -> Settings:
    values: dict[str, object] = {
        "auth_enabled": False,
        "report_store": "local",
        "agents_file": Path("AGENTS.md"),
        "workflow_file": Path("WORKFLOW.md"),
    }
    values.update(overrides)
    return Settings(**values)


def test_health_and_protocol_routes_are_registered() -> None:
    app = create_app(_settings())

    with TestClient(app) as client:
        response = client.get("/health")
        assert response.status_code == 200
        assert response.json()["oauth_enabled"] is False
        paths = {getattr(route, "path", None) for route in app.routes}
        schema_paths = app.openapi()["paths"]
        assert "/v1/responses" in schema_paths
        assert "/ag-ui" in schema_paths
        assert "/mcp" in paths
        assert "/a2a" in paths
        card = client.get("/a2a/.well-known/agent-card.json")
        assert card.status_code == 200
        assert card.json()["name"] == "MAF Due Diligence Agent"


def test_protocol_endpoints_require_bearer_token_when_auth_is_enabled() -> None:
    app = create_app(
        _settings(
            auth_enabled=True,
            oauth_issuer="https://issuer.example.test/realms/test",
            oauth_audience="maf-agent",
        )
    )
    client = TestClient(app)

    for endpoint in ("/v1/responses", "/ag-ui", "/mcp/", "/a2a/"):
        response = client.post(endpoint, json={})
        assert response.status_code == 401, endpoint
        assert response.json() == {"detail": "Missing bearer token."}


def test_invalid_responses_payload_is_rejected_before_model_call() -> None:
    app = create_app(_settings())
    client = TestClient(app)

    response = client.post("/v1/responses", json={"input": 42})

    assert response.status_code == 422


def test_instructions_are_combined_from_markdown_files(tmp_path: Path) -> None:
    agents = tmp_path / "AGENTS.md"
    workflow = tmp_path / "WORKFLOW.md"
    agents.write_text("primary instruction", encoding="utf-8")
    workflow.write_text("workflow instruction", encoding="utf-8")

    instructions = load_instructions(_settings(agents_file=agents, workflow_file=workflow))

    assert "primary instruction" in instructions
    assert "workflow instruction" in instructions


def test_keycloak_and_custom_role_claims_are_supported() -> None:
    claims = {
        "scope": "openid agent.invoke",
        "realm_access": {"roles": ["analyst"]},
        "resource_access": {"maf-agent": {"roles": ["agent-user"]}},
        "authorization": {"roles": ["custom-role"]},
    }

    assert _token_scopes(claims) == frozenset({"openid", "agent.invoke"})
    assert _token_roles(claims, "maf-agent", "authorization.roles") == frozenset(
        {"analyst", "agent-user", "custom-role"}
    )
