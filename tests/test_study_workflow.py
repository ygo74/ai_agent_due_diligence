from __future__ import annotations

from uuid import uuid4

import pytest
from agent_framework import (
    Agent,
    AgentSession,
    BaseChatClient,
    ChatResponse,
    Content,
    FunctionInvocationLayer,
    Message,
    MiddlewareFailure,
)

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.application.study_workflow import (
    PENDING_STUDY_QUESTION,
    StudyWorkflowError,
    StudyWorkflowGuard,
)
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.agent_framework.report_tools import (
    report_tools_for_service,
)
from maf_due_diligence_agent.infrastructure.agent_framework.study_workflow import (
    require_workflow,
    study_workflow_middleware,
)
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


def test_unspecified_message_yields_pending_question() -> None:
    guard = StudyWorkflowGuard()
    decision = guard.resolve("session-1", "Please evaluate this supplier.")
    assert not decision.resolved
    assert decision.pending_question == PENDING_STUDY_QUESTION


def test_switching_new_to_resume_is_explicit_and_resets() -> None:
    guard = StudyWorkflowGuard()
    guard.resolve("session-1", "/new")
    decision = guard.resolve("session-1", "/resume dossier-abcdefghijklmnop01")
    assert decision.resolved
    assert decision.mode == "resume"
    assert decision.dossier_id == "dossier-abcdefghijklmnop01"


def test_ambiguous_or_negated_choice_fails_closed_even_after_resolution() -> None:
    guard = StudyWorkflowGuard()
    guard.resolve("session-1", "/new")
    decision = guard.resolve("session-1", "this is not a new study")
    assert not decision.resolved
    assert decision.pending_question == PENDING_STUDY_QUESTION


@pytest.mark.parametrize(
    "text",
    [
        "fais une due diligence pour Modelml",
        "Je souhaite une due diligence pour Modelml",
        "Due diligence pour Modelml",
        "Please run a due diligence for Modelml",
    ],
)
def test_repeat_due_diligence_request_resets_mode(text) -> None:
    guard = StudyWorkflowGuard()
    guard.resolve("session-1", "/new")
    decision = guard.resolve("session-1", text)
    assert not decision.resolved
    assert decision.reset


def test_resume_requires_explicit_selected_dossier_for_reread() -> None:
    guard = StudyWorkflowGuard()
    guard.resolve("session-1", "étude existante")
    with pytest.raises(StudyWorkflowError):
        guard.record_list_reports("session-1", "dossier-abcdefghijklmnop01", [])


@pytest.mark.parametrize(
    "text", ["Should I start a new study?", "Nouvelle étude ou étude existante ?"]
)
def test_choice_question_is_not_consent(text):
    assert not StudyWorkflowGuard().resolve("s", text).resolved


def test_initialize_reservation_blocks_concurrent_mode_reset():
    guard = StudyWorkflowGuard()
    guard.resolve("s", "/new")
    guard.authorize_initialize("s")
    with pytest.raises(StudyWorkflowError):
        guard.resolve("s", "/new")
    guard.record_initialize("s", "a" * 16)
    guard.authorize_write("s", "a" * 16)


def test_initialize_reservation_is_atomic_and_once_only() -> None:
    guard = StudyWorkflowGuard()
    guard.resolve("session-1", "/new")
    guard.authorize_initialize("session-1")
    with pytest.raises(StudyWorkflowError):
        guard.authorize_initialize("session-1")
    guard.release_initialize("session-1")
    guard.authorize_initialize("session-1")
    guard.record_initialize("session-1", "dossier-abcdefghijklmnop01")
    with pytest.raises(StudyWorkflowError):
        guard.authorize_initialize("session-1")


class ScriptedClient(FunctionInvocationLayer, BaseChatClient):
    def __init__(self, script):
        super().__init__()
        self.script = list(script)
        self.call_count = 0

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        if self.call_count < len(self.script):
            name, arguments = self.script[self.call_count]
            self.call_count += 1
            contents = [
                Content.from_function_call(f"call-{self.call_count}", name, arguments=arguments)
            ]
        else:
            contents = [Content.from_text("Done.")]

        async def response():
            return ChatResponse(messages=[Message("assistant", contents)], response_id=str(uuid4()))

        assert not stream
        return response()


async def test_requires_workflow_scope_when_flag_enabled(tmp_path) -> None:
    service = ReportService(LocalReportStore(tmp_path))
    init_d, *_ = report_tools_for_service(service, require_study_choice=True)
    with (
        execution_scope(ExecutionIdentity("https://issuer.test", "alice")),
        pytest.raises(StudyWorkflowError),
    ):
        await init_d("demo")


async def test_new_study_with_real_report_tools_succeeds(tmp_path) -> None:
    service = ReportService(LocalReportStore(tmp_path))
    tools = report_tools_for_service(service, require_study_choice=True)
    agent = Agent(
        ScriptedClient([("initialize_dossier", {"label": "Acme"}), ("list_dossiers", {})]),
        tools=tools,
        middleware=[study_workflow_middleware(report_service=service)],
    )
    identity = ExecutionIdentity("https://issuer.test", "alice")
    with execution_scope(identity):
        response = await agent.run("/new", session=AgentSession())
    assert "Done." in response.text


async def test_resume_reread_failure_blocks_before_model_analysis(tmp_path) -> None:
    service = ReportService(LocalReportStore(tmp_path))
    with execution_scope(ExecutionIdentity("https://issuer.test", "alice")):
        dossier_id = (await service.initialize_dossier("demo")).dossier_id
    tools = report_tools_for_service(service, require_study_choice=True)
    client = ScriptedClient([("list_dossiers", {})])
    agent = Agent(client, tools=tools, middleware=[study_workflow_middleware()])
    with (
        execution_scope(ExecutionIdentity("https://issuer.test", "alice")),
        pytest.raises(MiddlewareFailure),
    ):
        await agent.run(f"/resume {dossier_id}", session=AgentSession())
    assert client.call_count == 0


async def test_streaming_pending_question_and_scope_binding(tmp_path) -> None:
    service = ReportService(LocalReportStore(tmp_path))
    tools = report_tools_for_service(service, require_study_choice=True)
    agent = Agent(
        ScriptedClient([("list_dossiers", {})]),
        tools=tools,
        middleware=[study_workflow_middleware(report_service=service)],
    )
    text = ""
    with execution_scope(ExecutionIdentity("https://issuer.test", "alice")):
        async for update in agent.run(
            "fais une due diligence", stream=True, session=AgentSession()
        ):
            text += update.text
    assert PENDING_STUDY_QUESTION in text


async def test_second_initialize_in_same_session_is_blocked(tmp_path) -> None:
    service = ReportService(LocalReportStore(tmp_path))
    tools = report_tools_for_service(service, require_study_choice=True)
    guard = StudyWorkflowGuard()
    middleware = [study_workflow_middleware(guard, report_service=service)]

    session = AgentSession()
    with execution_scope(ExecutionIdentity("https://issuer.test", "alice")):
        first = Agent(
            ScriptedClient([("initialize_dossier", {"label": "Acme"})]),
            tools=tools,
            middleware=middleware,
        )
        await first.run("/new", session=session)

    with execution_scope(ExecutionIdentity("https://issuer.test", "alice")):
        second = Agent(
            ScriptedClient([("initialize_dossier", {"label": "Acme"})]),
            tools=tools,
            middleware=middleware,
        )
        await second.run("continue", session=session)
        dossiers = await service.list_dossiers()
    assert len(dossiers.dossiers) == 1


def test_require_workflow_returns_none_when_flag_disabled() -> None:
    assert require_workflow(require_study_choice=False) is None
