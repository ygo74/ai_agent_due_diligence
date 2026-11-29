import asyncio
import json

import pytest
from agent_framework import Agent
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect
from test_progress import ToolClient, _assert_consistent, _decode

from maf_due_diligence_agent.app import create_app
from maf_due_diligence_agent.config import Settings


def _app(tmp_path, *, enabled=True, tool, arguments=None):
    settings = Settings(
        _env_file=None,
        auth_enabled=False,
        skills_enabled=False,
        reports_root=tmp_path,
        responses_progress_enabled=enabled,
    )
    return create_app(
        settings,
        agent=Agent(
            ToolClient([tool.__name__], arguments=arguments),
            tools=[tool],
            name="test-agent",
            description="Synthetic streaming test",
        ),
    )


@pytest.mark.parametrize("enabled,stream", [(True, True), (False, True), (True, False)])
def test_progress_option_applies_only_to_streaming_responses(tmp_path, enabled, stream):
    async def read_report():
        return "synthetic report"

    app = _app(tmp_path, enabled=enabled, tool=read_report)
    with TestClient(app) as client:
        response = client.post("/v1/responses", json={"input": "test", "stream": stream})
    assert response.status_code == 200
    if stream:
        events = [chunk for chunk in response.text.split("\n\n") if chunk.strip()]
        final = _assert_consistent(events)["response"]
    else:
        final = response.json()
    text = "".join(
        part.get("text", "")
        for item in final["output"]
        if item["type"] == "message"
        for part in item["content"]
    )
    assert ("Traitement de la demande" in text) is (enabled and stream)
    assert "Réponse finale inchangée." in text


@pytest.mark.parametrize("skills_enabled", [True, False])
def test_only_enabled_skill_metadata_is_exposed_in_progress(tmp_path, monkeypatch, skills_enabled):
    from maf_due_diligence_agent.bootstrap import application

    monkeypatch.setattr(
        application,
        "create_skills_provider",
        lambda *_: (object(), [{"name": "bank-diligence", "description": "Synthetic skill"}]),
    )

    async def load_skill(skill_name: str):
        return "synthetic skill instructions"

    app = create_app(
        Settings(
            _env_file=None,
            auth_enabled=False,
            skills_enabled=skills_enabled,
            reports_root=tmp_path,
        ),
        agent=Agent(
            ToolClient(
                ["load_skill"], arguments={"load_skill": {"skill_name": "bank-diligence"}}
            ),
            tools=[load_skill],
            name="test-agent",
            description="Synthetic streaming test",
        ),
    )
    with TestClient(app) as client:
        response = client.post("/v1/responses", json={"input": "test", "stream": True})
    assert response.status_code == 200
    events = [chunk for chunk in response.text.split("\n\n") if chunk.strip()]
    final = _assert_consistent(events)["response"]
    text = "".join(
        part.get("text", "")
        for item in final["output"]
        if item["type"] == "message"
        for part in item["content"]
    )
    assert "📚" in text
    assert ("`bank-diligence`" in text) is skills_enabled
    assert "synthetic skill instructions" not in text


async def _post(app, send):
    body = json.dumps({"input": "test", "stream": True}).encode()
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        await asyncio.Event().wait()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": "POST",
        "http_version": "1.1",
        "scheme": "http",
        "path": "/v1/responses",
        "raw_path": b"/v1/responses",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"localhost"), (b"content-type", b"application/json")],
        "server": ("localhost", 8000),
        "client": ("127.0.0.1", 12345),
    }
    await app(scope, receive, send)


async def test_http_body_delivers_progress_while_tool_is_blocked(tmp_path):
    release = asyncio.Event()
    finished = asyncio.Event()
    observed = asyncio.Event()
    chunks = []

    async def read_report(relative_path: str):
        assert relative_path == "deliverables/summary.md"
        await asyncio.wait_for(release.wait(), 3)
        finished.set()
        return "synthetic report"

    async def send(message):
        if message["type"] == "http.response.body" and message.get("body"):
            chunk = message["body"].decode()
            chunks.append(chunk)
            event = _decode(chunk)
            if "en cours" in event.get("delta", ""):
                assert not finished.is_set()
                assert "📖" in event["delta"]
                assert "`deliverables/summary.md`" in event["delta"]
                assert event["delta"].endswith("\n\n")
                observed.set()
                release.set()

    app = _app(
        tmp_path,
        tool=read_report,
        arguments={"read_report": {"relative_path": "deliverables/summary.md"}},
    )
    await asyncio.wait_for(_post(app, send), 5)
    assert observed.is_set() and finished.is_set()
    _assert_consistent(chunks)


async def test_http_request_cancellation_closes_tool(tmp_path):
    entered = asyncio.Event()
    closed = asyncio.Event()

    async def read_report():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    async def send(_):
        pass

    request = asyncio.create_task(_post(_app(tmp_path, tool=read_report), send))
    await asyncio.wait_for(entered.wait(), 2)
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    await asyncio.wait_for(closed.wait(), 2)


async def test_http_disconnect_closes_tool_and_producer(tmp_path):
    entered = asyncio.Event()
    closed = asyncio.Event()
    delivered = []

    async def read_report():
        entered.set()
        try:
            await asyncio.Event().wait()
        finally:
            closed.set()

    async def send(message):
        if message["type"] == "http.response.body" and message.get("body"):
            event = _decode(message["body"].decode())
            delivered.append(event)
            if "en cours" in event.get("delta", ""):
                await asyncio.wait_for(entered.wait(), 2)
                raise OSError("synthetic client disconnect")

    with pytest.raises(ClientDisconnect):
        await asyncio.wait_for(_post(_app(tmp_path, tool=read_report), send), 5)
    await asyncio.wait_for(closed.wait(), 2)
    assert all(event["type"] != "response.completed" for event in delivered)
