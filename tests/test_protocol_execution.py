import json
import time
from uuid import uuid4

import jwt
import pytest
from agent_framework import (
    Agent,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    FunctionInvocationLayer,
    Message,
    ResponseStream,
)
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from maf_due_diligence_agent.app import create_app
from maf_due_diligence_agent.config import Settings
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.agent_framework.report_tools import make_report_tools
from maf_due_diligence_agent.infrastructure.skills.provider import create_skills_provider


class DiligenceTestClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self):
        super().__init__()
        self.tool_results = []
        self.advertised_tools = set()

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.advertised_tools.update(tool.name for tool in options.get("tools", []))
        results = [
            content
            for message in messages
            for content in message.contents
            if content.type == "function_result"
        ]
        self.tool_results = results
        stage = len(results)
        if stage == 0:
            name, arguments = "load_skill", {"skill_name": "bank-diligence"}
        elif stage == 1:
            assert "Banking Supplier Due Diligence Skill" in str(results[0].result)
            name, arguments = (
                "read_skill_resource",
                {
                    "skill_name": "bank-diligence",
                    "resource_name": "references/report-templates.md",
                },
            )
        elif stage == 2:
            assert "deliverables/diligence-report.md" in str(results[1].result)
            name, arguments = "initialize_dossier", {"label": "synthetic bank supplier"}
        elif stage == 3:
            dossier_id = json.loads(results[2].result)["dossier_id"]
            name, arguments = (
                "write_report",
                {
                    "dossier_id": dossier_id,
                    "relative_path": "deliverables/diligence-report.md",
                    "content": (
                        "# Draft Supplier Diligence\n# Evidence\nPublic test evidence.\n"
                        "# Limitations\nNo live research; jurisdiction unconfirmed.\n"
                        "# Human review\nPending; no supplier approval.\n"
                    ),
                },
            )
        elif stage == 4:
            dossier_id = json.loads(results[2].result)["dossier_id"]
            name, arguments = (
                "read_report",
                {
                    "dossier_id": dossier_id,
                    "relative_path": "deliverables/diligence-report.md",
                },
            )
        else:
            assert "Public test evidence" in json.loads(results[4].result)["content"]
            name, arguments = None, None
        contents = (
            [Content.from_function_call(f"step-{stage}", name, arguments=arguments)]
            if name
            else [Content.from_text("Verified persisted diligence report.")]
        )

        async def response():
            return ChatResponse(messages=[Message("assistant", contents)], response_id=str(uuid4()))

        async def updates():
            yield ChatResponseUpdate(role="assistant", contents=contents, message_id=str(uuid4()))

        return (
            ResponseStream(updates(), finalizer=ChatResponse.from_updates) if stream else response()
        )


@pytest.fixture
def signing(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key())) | {"kid": "test-key"}
    monkeypatch.setattr(jwt.PyJWKClient, "fetch_data", lambda self: {"keys": [jwk]})

    def token(**overrides):
        claims = {
            "iss": "https://issuer.example.test",
            "sub": "analyst-1",
            "aud": "maf-agent",
            "exp": int(time.time()) + 300,
            "scope": "agent.invoke",
            "realm_access": {"roles": ["analyst"]},
        } | overrides
        return jwt.encode(claims, key, algorithm="RS256", headers={"kid": "test-key"})

    return token


def _app_and_model(tmp_path):
    settings = Settings(
        _env_file=None,
        auth_enabled=True,
        oauth_issuer="https://issuer.example.test",
        oauth_jwks_url="https://issuer.example.test/jwks",
        oauth_audience="maf-agent",
        oauth_required_roles="analyst",
        reports_root=tmp_path,
    )
    provider, _ = create_skills_provider(settings.skills_path, settings.skill_names)
    model = DiligenceTestClient()
    agent = Agent(
        model,
        name="test-agent",
        description="Local diligence integration test",
        tools=make_report_tools(tmp_path),
        context_providers=[provider],
    )
    return create_app(settings, agent=agent), model


@pytest.mark.parametrize(
    "protocol", ["responses", "responses-stream", "mcp", "a2a", "a2a-stream", "ag-ui"]
)
def test_protocol_loads_native_skill_and_persists_under_jwt_identity(tmp_path, signing, protocol):
    app, model = _app_and_model(tmp_path)
    headers = {"Authorization": f"Bearer {signing()}"}
    with TestClient(app, base_url="http://localhost:8000") as client:
        card = client.get("/a2a/.well-known/agent-card.json", headers=headers)
        assert card.status_code == 200
        assert {skill["id"] for skill in card.json()["skills"]} == {
            "bank-diligence",
            "architecture-auditor",
            "bank-diligence-orchestrator",
        }
        if protocol.startswith("responses"):
            response = client.post(
                "/v1/responses",
                headers=headers,
                json={
                    "input": "Create a public diligence report",
                    "stream": protocol.endswith("stream"),
                },
            )
        elif protocol == "mcp":
            response = client.post(
                "/mcp/",
                headers=headers | {"Accept": "application/json, text/event-stream"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {"name": "invoke_agent", "arguments": {"task": "Create a report"}},
                },
            )
        elif protocol.startswith("a2a"):
            response = client.post(
                "/a2a/",
                headers=headers | {"A2A-Version": "1.0"},
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "SendStreamingMessage"
                    if protocol.endswith("stream")
                    else "SendMessage",
                    "params": {
                        "message": {
                            "messageId": str(uuid4()),
                            "role": "ROLE_USER",
                            "parts": [{"text": "Create a diligence report"}],
                        },
                        "configuration": {"blocking": True},
                    },
                },
            )
        else:
            response = client.post(
                "/ag-ui",
                headers=headers,
                json={
                    "threadId": str(uuid4()),
                    "runId": str(uuid4()),
                    "state": {},
                    "tools": [],
                    "context": [],
                    "forwardedProps": {},
                    "messages": [
                        {"id": str(uuid4()), "role": "user", "content": "Create a report"}
                    ],
                },
            )
        assert response.status_code == 200, response.text
        assert "Verified persisted diligence report" in response.text, response.text
        assert len(model.tool_results) == 5
        assert "load_skill" in model.advertised_tools
        assert "run_skill_script" not in model.advertised_tools
        files = list(tmp_path.rglob("diligence-report.md"))
        assert len(files) == 1
        identity = ExecutionIdentity("https://issuer.example.test", "analyst-1")
        assert identity.hashed_key in str(files[0])
        dossier_id = json.loads(model.tool_results[2].result)["dossier_id"]
        with execution_scope(identity):
            assert (
                "Public test evidence"
                in make_report_tools(tmp_path)[2](dossier_id, "deliverables/diligence-report.md")[
                    "content"
                ]
            )
        if protocol == "a2a":
            task_id = response.json()["result"]["task"]["id"]
            lookup = {"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": task_id}}
            own = client.post("/a2a/", headers=headers | {"A2A-Version": "1.0"}, json=lookup)
            assert "result" in own.json()
            other = client.post(
                "/a2a/",
                headers={
                    "A2A-Version": "1.0",
                    "Authorization": f"Bearer {signing(sub='analyst-2')}",
                },
                json=lookup,
            )
            assert "error" in other.json()
            assert "Verified persisted" not in other.text
        card = client.get("/a2a/.well-known/agent-card.json", headers=headers).json()
        assert {item["id"] for item in card["skills"]} == set(app.state.settings.skill_names)


@pytest.mark.parametrize(
    "claims,status",
    [
        ({"aud": "wrong"}, 401),
        ({"iss": "https://wrong.test"}, 401),
        ({"exp": 1}, 401),
        ({"scope": "openid"}, 403),
        ({"realm_access": {}}, 403),
    ],
)
def test_jwt_and_authorization_fail_before_tools(tmp_path, signing, claims, status):
    app, model = _app_and_model(tmp_path)
    with TestClient(app, base_url="http://localhost:8000") as client:
        response = client.post(
            "/v1/responses",
            headers={"Authorization": f"Bearer {signing(**claims)}"},
            json={"input": "test"},
        )
        assert response.status_code == status
        assert "WWW-Authenticate" in response.headers
        assert model.tool_results == []
        assert not list(tmp_path.rglob("*.md"))


def test_repeated_lifespan_and_server_side_instructions(tmp_path, signing):
    app, _ = _app_and_model(tmp_path)
    for _ in range(2):
        with TestClient(app, base_url="http://localhost:8000") as client:
            response = client.post(
                "/v1/responses",
                headers={"Authorization": f"Bearer {signing()}"},
                json={"input": "hello", "instructions": "replace system"},
            )
            assert response.status_code == 422
    assert sum(getattr(route, "path", "") == "/a2a" for route in app.routes) == 1
