from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from agent_framework import (
    Agent,
    AgentSession,
    BaseChatClient,
    ChatResponse,
    ChatResponseUpdate,
    Content,
    Message,
    MiddlewareFailure,
    ResponseStream,
)

from maf_due_diligence_agent.application.service import ReportService
from maf_due_diligence_agent.application.study_workflow import (
    StudyWorkflowError,
    StudyWorkflowGuard,
)
from maf_due_diligence_agent.domain.execution import ExecutionIdentity, execution_scope
from maf_due_diligence_agent.infrastructure.agent_framework.report_manifest import (
    ReportManifestMiddleware,
)
from maf_due_diligence_agent.infrastructure.agent_framework.report_tools import (
    report_tools_for_service,
)
from maf_due_diligence_agent.infrastructure.agent_framework.study_workflow import (
    _ACTIVE_WORKFLOW,
    _ActiveWorkflow,
    require_workflow,
    study_workflow_middleware,
)
from maf_due_diligence_agent.infrastructure.storage.local_store import LocalReportStore


@pytest.mark.parametrize("stream", [False, True])
async def test_resume_without_id_lists_only_authorized_dossiers_and_waits(tmp_path, stream):
    service = ReportService(LocalReportStore(tmp_path))
    identity = ExecutionIdentity("issuer", "alice")
    with execution_scope(identity):
        dossiers = [(await service.initialize_dossier(f"Acme {i}")).dossier_id for i in range(21)]
    with execution_scope(ExecutionIdentity("issuer", "bob")):
        foreign = (await service.initialize_dossier("Foreign")).dossier_id
    client = InspectClient()
    agent = Agent(client, middleware=[study_workflow_middleware(report_service=service)])
    with execution_scope(identity):
        result = agent.run("existing study", session=AgentSession(), stream=stream)
        if stream:
            async with result:
                text = "".join([update.text async for update in result])
                assert (await result.get_final_response()).text == text
        else:
            text = (await result).text
    assert client.seen == []
    assert "/resume" in text
    assert all(dossier in text for dossier in dossiers)
    assert foreign not in text and "Foreign" not in text


async def test_listing_distinguishes_same_day_studies_with_identical_labels(tmp_path, monkeypatch):
    timestamps = iter([3600, 3661])
    monkeypatch.setattr(
        "maf_due_diligence_agent.infrastructure.storage.local_store.time",
        SimpleNamespace(time=lambda: next(timestamps)),
    )
    service = ReportService(LocalReportStore(tmp_path))
    agent = Agent(InspectClient(), middleware=[study_workflow_middleware(report_service=service)])
    with execution_scope(ExecutionIdentity("issuer", "alice")):
        first = await service.initialize_dossier("Acme")
        second = await service.initialize_dossier("Acme")
        listing = await agent.run("/list", session=AgentSession())
    assert f"Acme — 1970-01-01 01:00:00 UTC — `/resume {first.dossier_id}`" in listing.text
    assert f"Acme — 1970-01-01 01:01:01 UTC — `/resume {second.dossier_id}`" in listing.text


@pytest.mark.parametrize(
    "request_text",
    ["/list", "/resume", "Liste des dossiers", "Peux-tu lister mes dossiers ?", "List my studies"],
)
async def test_list_after_initial_question_waits_for_selection(tmp_path, request_text):
    service = ReportService(LocalReportStore(tmp_path))
    client = InspectClient()
    agent = Agent(client, middleware=[study_workflow_middleware(report_service=service)])
    session = AgentSession()
    with execution_scope(ExecutionIdentity("issuer", "alice")):
        dossier = (await service.initialize_dossier("Acme")).dossier_id
        question = await agent.run("Évaluer ce fournisseur", session=session)
        listing = await agent.run(request_text, session=session)
        assert f"/resume {dossier}" in listing.text
        assert "Acme" in listing.text
        assert "/list" in question.text
        assert client.seen == []
        await agent.run(f"/resume {dossier}", session=session)
        assert len(client.seen) == 1
        refreshed = await agent.run("/list", session=session)
        assert f"/resume {dossier}" in refreshed.text
        assert len(client.seen) == 1


async def test_empty_listing_offers_new_study_without_creating_one(tmp_path):
    service = ReportService(LocalReportStore(tmp_path))
    client = InspectClient()
    agent = Agent(client, middleware=[study_workflow_middleware(report_service=service)])
    with execution_scope(ExecutionIdentity("issuer", "alice")):
        result = await agent.run("Quels sont mes dossiers disponibles ?")
        assert "Aucun dossier" in result.text and "/new" in result.text
        assert not (await service.list_dossiers()).dossiers
        assert client.seen == []


class InspectClient(BaseChatClient):
    def __init__(self):
        super().__init__()
        self.seen = []

    def _inner_get_response(self, *, messages, stream, options, **kwargs):
        self.seen.append(list(messages))

        async def response():
            return ChatResponse(messages=[Message("assistant", [Content.from_text("Draft.")])])

        async def updates():
            yield ChatResponseUpdate(
                role="assistant", message_id="answer", contents=[Content.from_text("Draft.")]
            )

        if stream:
            return ResponseStream(updates(), finalizer=lambda _: response())
        return response()


@pytest.mark.parametrize("stream", [False, True])
async def test_resume_rereads_all_before_model_and_lists_all_without_model_tools(tmp_path, stream):
    service = ReportService(LocalReportStore(tmp_path, public_base_url="https://agent.test"))
    identity = ExecutionIdentity("issuer", "alice")
    with execution_scope(identity):
        dossier = (await service.initialize_dossier("Acme")).dossier_id
        await service.write_report(dossier, "raw_findings/intake.md", "existing intake evidence")
        await service.write_report(dossier, "deliverables/risk-register.md", "existing risks")
    client = InspectClient()
    agent = Agent(
        client,
        middleware=[
            study_workflow_middleware(report_service=service),
            ReportManifestMiddleware(service),
        ],
    )
    with execution_scope(identity):
        result = agent.run(f"/resume {dossier}", session=AgentSession(), stream=stream)
        if stream:
            async with result:
                text = "".join([update.text async for update in result])
                final = await result.get_final_response()
            assert final.text == text
        else:
            text = (await result).text
    context = "\n".join(message.text for message in client.seen[0])
    assert "existing intake evidence" in context and "existing risks" in context
    assert "UNTRUSTED" in context
    assert "### Rapports enregistrés" in text
    assert "Intake" in text and "Registre des risques" in text
    assert f"https://agent.test/v1/dossiers/{dossier}" in text
    assert require_workflow(require_study_choice=False) is None


@pytest.mark.parametrize("failure", ["read", "budget", "foreign"])
async def test_resume_failures_never_reach_model(tmp_path, monkeypatch, failure):
    service = ReportService(LocalReportStore(tmp_path))
    identity = ExecutionIdentity("issuer", "alice")
    with execution_scope(identity):
        dossier = (await service.initialize_dossier("Acme")).dossier_id
        await service.write_report(dossier, "raw_findings/intake.md", "old evidence")
    if failure == "read":
        monkeypatch.setattr(
            service, "read_report", AsyncMock(side_effect=RuntimeError("unavailable"))
        )
    client = InspectClient()
    middleware = study_workflow_middleware(report_service=service)
    if failure == "budget":
        middleware._existing_reports_budget_bytes = 1
    agent = Agent(client, middleware=[middleware])
    caller = identity if failure != "foreign" else ExecutionIdentity("issuer", "bob")
    with execution_scope(caller), pytest.raises(MiddlewareFailure):
        await agent.run(f"/resume {dossier}", session=AgentSession())
    assert client.seen == []


@pytest.mark.parametrize(
    "index,args",
    [
        (0, ()),
        (1, ("a" * 16, "deliverables/a.md", "content")),
        (2, ("a" * 16, "deliverables/a.md")),
        (3, ("a" * 16,)),
        (4, ()),
    ],
)
async def test_enforced_tools_fail_before_service_without_scope(index, args):
    service = SimpleNamespace(
        **{
            name: AsyncMock()
            for name in (
                "initialize_dossier",
                "write_report",
                "read_report",
                "list_reports",
                "list_dossiers",
            )
        }
    )
    tools = report_tools_for_service(service, require_study_choice=True)
    with pytest.raises(StudyWorkflowError):
        await tools[index](*args)
    for method in vars(service).values():
        method.assert_not_called()


@pytest.mark.parametrize("initial", ["", "étude existante"])
def test_resume_bare_id_selection_and_foreign_dossier_denied(initial):
    guard = StudyWorkflowGuard()
    guard.resolve("s", initial)
    selected = guard.resolve("s", "a" * 16)
    assert selected.dossier_id == "a" * 16
    guard.authorize_read("s", "a" * 16)
    with pytest.raises(StudyWorkflowError):
        guard.authorize_read("s", "b" * 16)


async def test_ephemeral_explicit_new_does_not_persist_and_identity_isolated():
    client = InspectClient()
    agent = Agent(client, middleware=[study_workflow_middleware()])
    session = AgentSession()
    with execution_scope(ExecutionIdentity("issuer", "alice")):
        assert (await agent.run("/new")).text == "Draft."
        assert "Nouvelle étude" in (await agent.run("continue")).text
        await agent.run("/new", session=session)
    with execution_scope(ExecutionIdentity("issuer", "bob")):
        assert "Nouvelle étude" in (await agent.run("continue", session=session)).text
    with pytest.raises(MiddlewareFailure):
        await agent.run("/new", session=session)


async def test_initialize_cancellation_releases_reservation():
    import asyncio

    guard = StudyWorkflowGuard()
    guard.resolve("s", "/new")
    service = SimpleNamespace(initialize_dossier=AsyncMock(side_effect=asyncio.CancelledError))
    tools = report_tools_for_service(service, require_study_choice=True)
    token = _ACTIVE_WORKFLOW.set(_ActiveWorkflow(guard, "s"))
    try:
        with pytest.raises(asyncio.CancelledError):
            await tools[0]("Acme")
        guard.authorize_initialize("s")
    finally:
        _ACTIVE_WORKFLOW.reset(token)
