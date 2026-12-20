import asyncio
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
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
        self.context = "\n".join(message.text for message in messages)
        self.instructions = options.get("instructions", "")
        if "UNTRUSTED EXISTING REPORT CONTEXT" in self.context:

            async def resumed():
                yield ChatResponseUpdate(
                    role="assistant", contents=[Content.from_text("Resumed.")], message_id="r"
                )

            return ResponseStream(resumed(), finalizer=ChatResponse.from_updates)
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


def _settings(tmp_path):
    settings = Settings(
        _env_file=None,
        auth_enabled=True,
        oauth_issuer="https://issuer.example.test",
        oauth_jwks_url="https://issuer.example.test/jwks",
        oauth_audience="maf-agent",
        oauth_required_roles="analyst",
        reports_root=tmp_path,
    )
    return settings


def _app_and_model(tmp_path):
    settings = _settings(tmp_path)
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


@pytest.fixture
def interactive_agent(tmp_path, signing, monkeypatch):
    from maf_due_diligence_agent.infrastructure.agent_framework import factory

    model = DiligenceTestClient()
    monkeypatch.setattr(factory, "OpenAIChatClient", lambda **kwargs: model)
    app = create_app(_settings(tmp_path))
    profile = {"version": 1, "jsonSchema": "draft-07-subset", "widgets": ["buttons", "data-table"]}
    with TestClient(app, base_url="http://localhost:8000") as client:

        def run(
            interrupt=None,
            payload=None,
            *,
            subject="analyst-1",
            thread="t",
            text="Étudier Acme",
            ui=True,
            frontend=None,
        ):
            body = {
                "threadId": thread,
                "runId": str(uuid4()),
                "state": {"step": 1},
                "tools": [],
                "context": [],
                "forwardedProps": {"librechat": {"aguiInput": profile}} if ui else {},
                "messages": [{"id": str(uuid4()), "role": "user", "content": text}],
            }
            if interrupt:
                answer = {"interruptId": interrupt["id"], "status": "cancelled"}
                if payload is not None:
                    answer.update(status="resolved", payload=payload)
                body.update(resume=[answer], messages=[])
            if frontend:
                body.update(frontend)
            response = client.post(
                "/ag-ui", json=body, headers={"Authorization": f"Bearer {signing(sub=subject)}"}
            )
            assert response.status_code == 200, response.text
            return [
                json.loads(line[5:])
                for line in response.text.splitlines()
                if line.startswith("data:")
            ]

        yield run, app.state.report_service, model


def _frontend(messages=None, version="1.0.0"):
    data = {
        "forwardedProps": {},
        "context": [
            {"description": "user_locale", "value": "en-GB"},
            {"description": "ui_contract_version", "value": version},
        ],
        "tools": [
            {"name": name, "description": "UI", "parameters": {"type": "object"}}
            for name in ("ask_user_question", "render_output")
        ],
    }
    if messages:
        data["messages"] = messages
    return data


def _answer(events, index=0, *, status="answered"):
    start = next(
        e
        for e in events
        if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == "ask_user_question"
    )
    assert start["toolCallName"] == "ask_user_question"
    call_id = start["toolCallId"]
    raw = next(
        e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS" and e["toolCallId"] == call_id
    )
    question = json.loads(raw)["questions"][0]
    assert 2 <= len(question["options"]) <= 6
    label = question["options"][index]["label"]
    result = {"status": status}
    if status == "answered":
        result["answers"] = {question["id"]: {"selected": [label]}}
    return [
        {"id": "u", "role": "user", "content": "Étudier Acme"},
        {
            "id": "a",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": "ask_user_question", "arguments": raw},
                }
            ],
        },
        {"id": "r", "role": "tool", "toolCallId": call_id, "content": json.dumps(result)},
    ]


def _tool_details(events):
    calls = {}
    for event in events:
        if event["type"] == "TOOL_CALL_START":
            calls[event["toolCallId"]] = {"name": event["toolCallName"], "args": ""}
        elif event["type"] == "TOOL_CALL_ARGS":
            calls[event["toolCallId"]]["args"] += event["delta"]
        elif event["type"] == "TOOL_CALL_RESULT":
            try:
                output = json.loads(event["content"])
            except json.JSONDecodeError:
                output = event["content"]
            calls[event["toolCallId"]]["output"] = output
    for call in calls.values():
        call["args"] = json.loads(call["args"])
    return list(calls.values())


@pytest.mark.parametrize("frontend", [False, True])
def test_report_operations_stream_while_resume_is_blocked(tmp_path, monkeypatch, frontend):
    from maf_due_diligence_agent.infrastructure.agent_framework import factory
    from maf_due_diligence_agent.presentation.protocols.ag_ui import StudyAGUIAgent

    monkeypatch.setattr(factory, "OpenAIChatClient", lambda **kwargs: DiligenceTestClient())
    app = create_app(_settings(tmp_path))
    service = app.state.report_service
    agent = StudyAGUIAgent(app.state.agent, service)

    async def check():
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            dossier = await service.initialize_dossier("Synthetic study")
            await service.write_report(dossier.dossier_id, "deliverables/notes.md", "Recheck")
            body = {
                "thread_id": "live",
                "run_id": "first",
                "state": {},
                "tools": [],
                "context": [],
                "forwarded_props": {},
                "messages": [
                    {"id": "user", "role": "user", "content": "/resume " + dossier.dossier_id}
                ],
            }
            if frontend:
                body.update(_frontend())
                body["messages"] = [{"id": "user", "role": "user", "content": "Étudier Acme"}]
                first = [e.model_dump(mode="json", by_alias=True) async for e in agent.run(body)]
                body.update(messages=_answer(first, 1), run_id="list")
                listing = [e.model_dump(mode="json", by_alias=True) async for e in agent.run(body)]
                body.update(messages=_answer(listing), run_id="resume")

            listed, read = asyncio.Event(), asyncio.Event()
            list_release, read_release = asyncio.Event(), asyncio.Event()
            original_list, original_read = service.list_reports, service.read_report

            async def slow_list(*args, **kwargs):
                listed.set()
                await list_release.wait()
                return await original_list(*args, **kwargs)

            async def slow_read(*args, **kwargs):
                read.set()
                await read_release.wait()
                return await original_read(*args, **kwargs)

            monkeypatch.setattr(service, "list_reports", slow_list)
            monkeypatch.setattr(service, "read_report", slow_read)
            source = agent.run(body)
            events = []

            async def next_event():
                event = await asyncio.wait_for(anext(source), 5)
                result = event.model_dump(mode="json", by_alias=True)
                events.append(result)
                return result

            try:
                assert (await next_event())["type"] == "RUN_STARTED"
                for name, entered, release in [
                    ("list_reports", listed, list_release),
                    ("read_report", read, read_release),
                ]:
                    start = await next_event()
                    assert start["type"] == "TOOL_CALL_START" and start["toolCallName"] == name
                    assert (await next_event())["type"] == "TOOL_CALL_ARGS"
                    assert (await next_event())["type"] == "TOOL_CALL_END"
                    await asyncio.wait_for(entered.wait(), 5)
                    pending = asyncio.create_task(next_event())
                    await asyncio.sleep(0)
                    assert not pending.done()
                    assert not any(e["type"] == "RUN_FINISHED" for e in events)
                    release.set()
                    assert (await pending)["type"] == "TOOL_CALL_RESULT"
                events.extend([e.model_dump(mode="json", by_alias=True) async for e in source])
                assert events[-1]["type"] == "RUN_FINISHED"
                assert "Resumed." in str(events)
            finally:
                list_release.set()
                read_release.set()
                await source.aclose()

    asyncio.run(check())


def test_model_tool_streams_before_its_execution_finishes(tmp_path, monkeypatch):
    from maf_due_diligence_agent.infrastructure.agent_framework import factory
    from maf_due_diligence_agent.presentation.protocols.ag_ui import StudyAGUIAgent

    monkeypatch.setattr(factory, "OpenAIChatClient", lambda **kwargs: DiligenceTestClient())
    app = create_app(_settings(tmp_path))
    service = app.state.report_service
    agent = StudyAGUIAgent(app.state.agent, service)

    async def check():
        entered, release = asyncio.Event(), asyncio.Event()
        original = service.read_report

        async def slow_read(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)

        monkeypatch.setattr(service, "read_report", slow_read)
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            source = agent.run(
                {
                    "thread_id": "model",
                    "run_id": "r",
                    "state": {},
                    "tools": [],
                    "context": [],
                    "forwarded_props": {},
                    "messages": [{"id": "u", "role": "user", "content": "/new Acme"}],
                }
            )
            try:
                while True:
                    event = await asyncio.wait_for(anext(source), 5)
                    if event.type == "TOOL_CALL_START" and event.tool_call_name == "read_report":
                        break
                    assert event.type != "RUN_FINISHED"
                await asyncio.wait_for(entered.wait(), 5)
                assert not release.is_set()
                release.set()
                events = [e.model_dump(mode="json", by_alias=True) async for e in source]
                assert events[-1]["type"] == "RUN_FINISHED"
                assert any(e["type"] == "TOOL_CALL_RESULT" for e in events)
            finally:
                release.set()
                await source.aclose()

    asyncio.run(check())


def test_report_stream_cancellation_stops_the_pending_read(tmp_path, monkeypatch):
    from maf_due_diligence_agent.infrastructure.agent_framework import factory
    from maf_due_diligence_agent.presentation.protocols.ag_ui import StudyAGUIAgent

    monkeypatch.setattr(factory, "OpenAIChatClient", lambda **kwargs: DiligenceTestClient())
    app = create_app(_settings(tmp_path))
    service = app.state.report_service
    agent = StudyAGUIAgent(app.state.agent, service)

    async def check():
        entered, cancelled = asyncio.Event(), asyncio.Event()

        async def slow_listing(*args, **kwargs):
            entered.set()
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        monkeypatch.setattr(service, "list_dossiers", slow_listing)
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            source = agent.run(
                {
                    "thread_id": "cancel",
                    "run_id": "r",
                    "state": {},
                    "tools": [],
                    "context": [],
                    "forwarded_props": {},
                    "messages": [{"id": "u", "role": "user", "content": "/list"}],
                }
            )
            assert (await anext(source)).type == "RUN_STARTED"
            assert (await asyncio.wait_for(anext(source), 5)).tool_call_name == "list_dossiers"
            await asyncio.wait_for(entered.wait(), 5)
            await asyncio.wait_for(source.aclose(), 5)
            assert cancelled.is_set()

    asyncio.run(check())


def test_text_mode_preserves_model_tool_details(interactive_agent):
    run, _, _ = interactive_agent
    events = run(text="/new Étudier Acme", ui=False)
    assert events[-1]["type"] == "RUN_FINISHED"
    calls = _tool_details(events)
    assert [call["name"] for call in calls] == [
        "load_skill",
        "read_skill_resource",
        "initialize_dossier",
        "write_report",
        "read_report",
    ]
    assert calls[0]["args"] == {"skill_name": "bank-diligence"}
    assert calls[3]["args"]["relative_path"] == "deliverables/diligence-report.md"
    assert calls[3]["output"]["dossier_id"] == calls[2]["output"]["dossier_id"]
    assert "Public test evidence" in calls[4]["output"]["content"]
    assert "Verified persisted diligence report" in str(events)


def test_text_mode_lists_and_rereads_with_tool_details(interactive_agent):
    run, service, _ = interactive_agent

    async def seed():
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            dossier = await service.initialize_dossier("Synthetic study")
            await service.write_report(dossier.dossier_id, "deliverables/notes.md", "Recheck")
            return dossier.dossier_id

    dossier_id = asyncio.run(seed())
    events = run(text="/list", ui=False)
    assert events[-1]["type"] == "RUN_FINISHED"
    calls = _tool_details(events)
    assert [call["name"] for call in calls] == ["list_dossiers"]
    assert calls[0]["args"] == {"cursor": ""}
    assert calls[0]["output"]["dossiers"][0]["dossier_id"] == dossier_id
    assert f"/resume {dossier_id}" in str(events)
    other = _tool_details(run(text="/list", ui=False, subject="other"))
    assert other[0]["output"]["dossiers"] == []
    events = run(text=f"/resume {dossier_id}", ui=False)
    assert events[-1]["type"] == "RUN_FINISHED"
    calls = _tool_details(events)
    assert [call["name"] for call in calls] == ["list_reports", "read_report"]
    assert calls[1]["args"] == {"dossier_id": dossier_id, "relative_path": "deliverables/notes.md"}
    assert calls[1]["output"]["content"] == "Recheck"
    assert "Resumed." in str(events)


def test_text_mode_initial_question_has_no_fabricated_tools(interactive_agent):
    run, _, _ = interactive_agent
    events = run(ui=False)
    assert events[-1]["type"] == "RUN_FINISHED"
    assert "Nouvelle étude" in str(events)
    assert not _tool_details(events)


def test_frontend_selection_is_scoped_and_consumed_once(interactive_agent):
    run, _, model = interactive_agent
    events = run(frontend=_frontend())
    assert "New study" in str(events) and events[-1]["type"] == "RUN_FINISHED"
    answer = _answer(events)
    assert run(frontend=_frontend(answer), subject="other")[-1]["type"] == "RUN_ERROR"
    invalid = dict(answer[-1], content='{"action":"Other"}')
    assert run(frontend=_frontend([*answer[:-1], invalid]))[-1]["type"] == "RUN_ERROR"
    events = run(frontend=_frontend(answer))
    assert "Verified persisted diligence report" in str(events), events
    assert {e["toolCallName"] for e in events if e["type"] == "TOOL_CALL_START"} >= {
        "load_skill",
        "read_skill_resource",
        "initialize_dossier",
        "write_report",
        "read_report",
    }
    assert "en-GB" in model.instructions and "Étudier Acme" in model.context
    assert {"ask_user_question", "render_output"} <= model.advertised_tools
    assert run(frontend=_frontend(answer))[-1]["type"] == "RUN_ERROR"


@pytest.mark.parametrize(
    "selection",
    [
        "New study",
        {"selected": []},
        {"selected": ["New study", "Existing study"]},
        {"selected": ["Unknown"]},
        {"selected": [None]},
        {"selected": "New study"},
        {"selected": ["New study"], "other": "Other supplier"},
        {"other": "New study"},
    ],
)
def test_frontend_invalid_selection_does_not_consume_checkpoint(interactive_agent, selection):
    run, _, model = interactive_agent
    answer = _answer(run(frontend=_frontend()))
    result = json.loads(answer[-1]["content"])
    result["answers"]["action"] = selection
    invalid = dict(answer[-1], content=json.dumps(result))
    assert run(frontend=_frontend([*answer[:-1], invalid]))[-1]["type"] == "RUN_ERROR"
    assert not model.advertised_tools
    assert "Verified persisted diligence report" in str(run(frontend=_frontend(answer)))


def test_frontend_selection_requires_answered_status(interactive_agent):
    run, _, model = interactive_agent
    answer = _answer(run(frontend=_frontend()))
    result = json.loads(answer[-1]["content"])
    del result["status"]
    invalid = dict(answer[-1], content=json.dumps(result))
    assert run(frontend=_frontend([*answer[:-1], invalid]))[-1]["type"] == "RUN_ERROR"
    assert not model.advertised_tools
    assert "Verified persisted diligence report" in str(run(frontend=_frontend(answer)))


@pytest.mark.skipif(not os.environ.get("LIBRECHAT_ROOT"), reason="LibreChat checkout required")
@pytest.mark.parametrize("locale", ["fr-FR", "en-GB"])
def test_frontend_librechat_contract_roundtrip(interactive_agent, locale):
    # Load the client's actual tools and validators, without duplicating its schemas in the agent.
    def contract(operation, value=None):
        script = """
const fs = require('node:fs');
const c = require('./packages/ui-contract');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const result = input.operation === 'tools'
  ? {tools: c.UI_TOOLS, version: c.UI_CONTRACT_VERSION}
  : input.operation === 'answer'
    ? c.validateAnswer(input.value.questions, input.value.result)
    : c.validateAsk(input.value);
process.stdout.write(JSON.stringify(result));
"""
        return json.loads(
            subprocess.check_output(
                ["node", "-e", script],
                cwd=os.environ["LIBRECHAT_ROOT"],
                input=json.dumps({"operation": operation, "value": value}).encode(),
            )
        )

    shared = contract("tools")
    frontend = _frontend(version=shared["version"])
    frontend["tools"] = shared["tools"]
    frontend["context"][0]["value"] = locale
    run, _, _ = interactive_agent
    events = run(frontend=frontend)
    ask = json.loads(_answer(events)[1]["toolCalls"][0]["function"]["arguments"])
    assert contract("ask", ask)["ok"]
    expected = "Nouvelle étude" if locale == "fr-FR" else "New study"
    assert ask["questions"][0]["options"][0]["label"] == expected
    messages = _answer(events)
    assert contract("answer", {"questions": ask, "result": json.loads(messages[-1]["content"])})[
        "ok"
    ]
    events = run(frontend=dict(frontend, messages=messages))
    assert events[-1]["type"] == "RUN_FINISHED"
    assert "Verified persisted diligence report" in str(events)


def test_frontend_pagination_resume_and_cancel(interactive_agent):
    run, service, model = interactive_agent

    async def seed():
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            ids = [(await service.initialize_dossier(f"Test {i}")).dossier_id for i in range(5)]
            await service.write_report(sorted(ids)[4], "deliverables/notes.md", "Recheck")

    asyncio.run(seed())
    first = run(frontend=_frontend(_answer(run(frontend=_frontend()), 1)))
    assert "Next" in str(first)
    second = run(frontend=_frontend(_answer(first, -1)))
    assert "Previous" in str(second)
    assert "Resumed." in str(run(frontend=_frontend(_answer(second))))
    assert "Recheck" in model.context
    events = run(frontend=_frontend(), thread="decline")
    result = run(frontend=_frontend(_answer(events, status="declined")), thread="decline")
    assert [e["type"] for e in result] == ["RUN_STARTED", "RUN_FINISHED"]
    assert "/list" in str(run(frontend=_frontend(version="2.0.0"), thread="v2"))


def test_frontend_skipped_form_does_not_authorize_a_study(interactive_agent):
    run, _, model = interactive_agent
    events = run(frontend=_frontend())
    skipped = _answer(events, status="skipped")
    skipped.append({"role": "user", "content": "Other supplier", "id": "next"})
    replacement = run(frontend=_frontend(skipped))
    assert "New study" in str(replacement)
    assert run(frontend=_frontend(_answer(events)))[-1]["type"] == "RUN_ERROR"
    assert not model.advertised_tools


@pytest.mark.parametrize("unsafe", [False, True])
def test_frontend_model_tool_roundtrip(interactive_agent, monkeypatch, unsafe):
    run, _, model = interactive_agent
    rendered = "https://example.org/fake" if unsafe else "Structured summary"
    calls = []

    def respond(*, messages, options, **kwargs):
        results = [c for m in messages for c in m.contents if c.type == "function_result"]
        calls.append([c.result for c in results])
        if not results:
            contents = [
                Content.from_function_call(
                    "ask",
                    "ask_user_question",
                    arguments={
                        "questions": [{"id": "country", "type": "text", "question": "Country?"}]
                    },
                )
            ]
        elif len(results) == 1:
            contents = [
                Content.from_text("Structured summary"),
                Content.from_function_call(
                    "output",
                    "render_output",
                    arguments={"blocks": [{"type": "markdown", "text": rendered}]},
                ),
            ]
        else:
            contents = [Content.from_text("Continued.")]

        async def updates():
            yield ChatResponseUpdate(role="assistant", message_id=str(uuid4()), contents=contents)

        return ResponseStream(updates(), finalizer=ChatResponse.from_updates)

    monkeypatch.setattr(model, "_inner_get_response", respond)
    messages = [{"role": "user", "id": "u", "content": "/new"}]
    for name, result in (
        ("ask_user_question", {"status": "declined"}),
        ("render_output", {"status": "displayed"}),
    ):
        events = run(frontend=_frontend(messages))
        if unsafe and name == "render_output":
            assert events[-1]["type"] == "RUN_ERROR"
            assert rendered not in str(events)
            return
        assert events[-1]["type"] == "RUN_FINISHED", events
        start = next(
            e for e in events if e["type"] == "TOOL_CALL_START" and e["toolCallName"] == name
        )
        assert start["toolCallName"] == name
        args = "".join(e["delta"] for e in events if e["type"] == "TOOL_CALL_ARGS")
        assert not any(e["type"] == "TEXT_MESSAGE_CONTENT" for e in events)
        if name == "render_output":
            assert rendered in args
        messages.extend(
            [
                {
                    "id": str(uuid4()),
                    "role": "assistant",
                    "toolCalls": [
                        {
                            "id": start["toolCallId"],
                            "type": "function",
                            "function": {"name": name, "arguments": args},
                        }
                    ],
                },
                {
                    "id": str(uuid4()),
                    "role": "tool",
                    "toolCallId": start["toolCallId"],
                    "content": json.dumps(result),
                },
            ]
        )
    messages.append({"id": "follow", "role": "user", "content": "Continue"})
    assert "Continued." in str(run(frontend=_frontend(messages)))
    assert "declined" in str(calls[-1]) and "displayed" in str(calls[-1])


def _interrupt(events):
    events = [event for event in events if not event["type"].startswith("TOOL_CALL_")]
    assert [event["type"] for event in events] == [
        "RUN_STARTED",
        "STATE_SNAPSHOT",
        "MESSAGES_SNAPSHOT",
        "RUN_FINISHED",
    ], events
    assert events[1]["snapshot"] == {"step": 1}
    assert events[2]["messages"][0]["content"] == "Étudier Acme"
    outcome = events[-1]["outcome"]
    assert outcome["type"] == "interrupt"
    (request,) = outcome["interrupts"]
    assert request["reason"] == "input_required" and "toolCallId" not in request
    return request


def test_interactive_new_study(interactive_agent, tmp_path):
    run, _, model = interactive_agent
    choice = _interrupt(run())
    assert choice["metadata"]["ui"] == {"version": 1, "widget": "buttons"}
    assert not model.advertised_tools
    events = run(choice, {"action": "new"})
    assert "Verified persisted diligence report" in str(events), events
    assert "Étudier Acme" in model.context
    assert len(list(tmp_path.rglob("diligence-report.md"))) == 1
    assert run(choice, {"action": "new"})[-1]["code"] == "INVALID_STUDY_RESUME"


def test_interactive_scoping_validation_and_cancel(interactive_agent):
    run, _, model = interactive_agent
    choice = _interrupt(run())
    for kwargs in ({"thread": "other"}, {"subject": "other"}):
        assert run(choice, {"action": "new"}, **kwargs)[-1]["type"] == "RUN_ERROR"
    assert run(choice, {"action": "new", "extra": True})[-1]["type"] == "RUN_ERROR"
    empty = _interrupt(run(choice, {"action": "resume"}))
    assert "Aucun dossier" in empty["message"]
    assert run(empty, {"action": "resume"})[-1]["type"] == "RUN_ERROR"
    assert run(empty)[-1]["type"] == "RUN_FINISHED"
    assert run(empty, {"action": "new"})[-1]["type"] == "RUN_ERROR"
    assert _interrupt(run())["metadata"]["ui"]["widget"] == "buttons"
    assert not model.advertised_tools
    assert "/list" in str(run(ui=False, thread="legacy"))


def test_concurrent_study_submission_is_consumed_once(interactive_agent):
    run, _, _ = interactive_agent
    choice = _interrupt(run())
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [pool.submit(run, choice, {"action": "resume"}) for _ in range(2)]
    assert sorted(result.result()[-1]["type"] for result in results) == [
        "RUN_ERROR",
        "RUN_FINISHED",
    ]


def test_interactive_listing_pages_and_reread(interactive_agent):
    run, service, model = interactive_agent

    async def seed():
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "other")):
            foreign = await service.initialize_dossier("Private")
        with execution_scope(ExecutionIdentity("https://issuer.example.test", "analyst-1")):
            ids = [(await service.initialize_dossier(f"Acme {i}")).dossier_id for i in range(201)]
            await service.write_report(
                sorted(ids)[50], "deliverables/notes.md", "Evidence to reread"
            )
        return foreign.dossier_id, sorted(ids)

    foreign, ids = asyncio.run(seed())
    table = _interrupt(run(_interrupt(run()), {"action": "resume"}))
    ui = table["metadata"]["ui"]
    assert ui["widget"] == "data-table" and ui["valueField"] == "dossierId"
    assert foreign not in str(table) and "Private" not in str(table)
    assert [row["dossierId"] for row in ui["rows"][:-1]] == ids[:50]
    assert all(row["label"].endswith(" UTC") for row in ui["rows"][:-1])
    for invalid in (foreign, ids[-1]):
        assert run(table, {"dossierId": invalid})[-1]["type"] == "RUN_ERROR"
    last = _interrupt(run(table, {"dossierId": ui["rows"][-1]["dossierId"]}))
    assert ids[50] in last["responseSchema"]["properties"]["dossierId"]["enum"]
    result = run(last, {"dossierId": ids[50]})
    assert "Resumed." in str(result), result
    assert "Evidence to reread" in model.context and "Étudier Acme" in model.context


def test_interactive_expired(interactive_agent, monkeypatch):
    from datetime import timedelta

    from maf_due_diligence_agent.presentation.protocols import ag_ui

    run, _, model = interactive_agent
    monkeypatch.setattr(ag_ui, "_TTL", timedelta(seconds=-1))
    expired = _interrupt(run())
    assert run(expired, {"action": "new"})[-1]["type"] == "RUN_ERROR"
    assert not model.advertised_tools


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
                    "input": "/new Create a public diligence report",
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
                    "params": {
                        "name": "invoke_agent",
                        "arguments": {"task": "/new Create a report"},
                    },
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
                            "parts": [{"text": "/new Create a diligence report"}],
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
                        {"id": str(uuid4()), "role": "user", "content": "/new Create a report"}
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
                in asyncio.run(
                    make_report_tools(tmp_path)[2](dossier_id, "deliverables/diligence-report.md")
                )["content"]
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
