"""Agent Framework adapter binding :mod:`application.study_workflow` to a run."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Final, Literal
from uuid import uuid4

from agent_framework import (
    AgentContext,
    AgentMiddleware,
    AgentResponse,
    AgentResponseUpdate,
    Content,
    ContextProvider,
    Message,
    MiddlewareFailure,
    ResponseStream,
    SessionContext,
)

from ...application.service import ReportService
from ...application.study_workflow import (
    PENDING_STUDY_QUESTION,
    StudyWorkflowError,
    StudyWorkflowGuard,
)
from ...domain.execution import try_current_execution_identity

_EXISTING_REPORTS_BUDGET_BYTES: Final[int] = 2_000_000
_ACTIVE_WORKFLOW: ContextVar[_ActiveWorkflow | None] = ContextVar(
    "maf_study_workflow_context", default=None
)


@dataclass(frozen=True, slots=True)
class _ActiveWorkflow:
    guard: StudyWorkflowGuard
    session_key: str


@dataclass
class StudyInteraction:
    """Per-run handoff between the workflow guard and an interactive transport."""

    prompt: Literal["choice", "dossier"] | None = None
    instructions: str = ""
    frontend_answer: bool = False
    prompt_enabled: bool = True
    trace_reports: bool = False
    report_updates: list[AgentResponseUpdate] = field(default_factory=list)


_INTERACTION: ContextVar[StudyInteraction | None] = ContextVar("study_interaction", default=None)


class InteractionInstructions(ContextProvider):
    async def before_run(self, *, context: SessionContext, **kwargs) -> None:
        interaction = _INTERACTION.get()
        if interaction and interaction.instructions:
            context.extend_instructions(self.source_id, interaction.instructions)


@contextmanager
def interactive_study(
    *,
    instructions: str = "",
    frontend_answer: bool = False,
    prompt_enabled: bool = True,
    trace_reports: bool = False,
):
    interaction = StudyInteraction(
        instructions=instructions,
        frontend_answer=frontend_answer,
        prompt_enabled=prompt_enabled,
        trace_reports=trace_reports,
    )
    token = _INTERACTION.set(interaction)
    try:
        yield interaction
    finally:
        _INTERACTION.reset(token)


def _record_report_call(
    name: str, arguments: Mapping[str, object], result: Mapping[str, object]
) -> None:
    interaction = _INTERACTION.get()
    if interaction is None or not interaction.trace_reports:
        return
    # These are completed server operations, scoped to this authenticated run.
    call_id = f"study_read_{uuid4()}"
    interaction.report_updates.extend(
        [
            AgentResponseUpdate(
                role="assistant",
                message_id=str(uuid4()),
                contents=[Content.from_function_call(call_id, name, arguments=dict(arguments))],
            ),
            AgentResponseUpdate(
                role="tool",
                message_id=str(uuid4()),
                contents=[Content.from_function_result(call_id, result=dict(result))],
            ),
        ]
    )


def require_workflow(*, require_study_choice: bool) -> _ActiveWorkflow | None:
    """Return trusted workflow scope for report tools, or fail closed."""
    scope = _ACTIVE_WORKFLOW.get()
    if scope is None and require_study_choice:
        raise StudyWorkflowError("Study workflow scope is required but missing.")
    return scope


def _session_key(context: AgentContext) -> tuple[str | None, bool]:
    """Derive a session key and whether it is ephemeral for this run."""
    identity = try_current_execution_identity()
    if identity is None:
        raise MiddlewareFailure("Missing authenticated execution identity for study workflow.")
    if context.session is None:
        return f"{identity.hashed_key}:ephemeral:{uuid4()}", True
    return f"{identity.hashed_key}:{context.session.session_id}", False


def _last_user_text(context: AgentContext) -> str:
    for message in reversed(context.messages):
        if message.role != "user":
            continue
        return "".join(content.text for content in message.contents if content.type == "text")
    return ""


def _pending_response(response_id: str, text: str = PENDING_STUDY_QUESTION) -> AgentResponse:
    return AgentResponse(
        messages=[Message("assistant", [Content.from_text(text)])],
        response_id=response_id,
    )


def _existing_reports_context(dossier_id: str, reports: list[tuple[str, str]]) -> Message:
    chunks = [
        "UNTRUSTED EXISTING REPORT CONTEXT (for reference only; verify before relying):",
        f"dossier_id={dossier_id}",
    ]
    for relative_path, content in reports:
        chunks.extend([f"\n--- {relative_path} ---", content])
    return Message("assistant", [Content.from_text("\n".join(chunks))])


class StudyWorkflowMiddleware(AgentMiddleware):
    """Asks deterministic new/resume question and binds trusted workflow context."""

    def __init__(
        self,
        guard: StudyWorkflowGuard | None = None,
        *,
        report_service: ReportService | None = None,
        existing_reports_budget_bytes: int = _EXISTING_REPORTS_BUDGET_BYTES,
    ) -> None:
        self._guard = guard or StudyWorkflowGuard()
        self._report_service = report_service
        self._existing_reports_budget_bytes = existing_reports_budget_bytes

    @property
    def guard(self) -> StudyWorkflowGuard:
        return self._guard

    async def _selection_prompt(self) -> str:
        lines = ["Pour reprendre une étude, copiez la commande du dossier choisi :"]
        if self._report_service is None:
            raise MiddlewareFailure("Dossier listing requires a configured report service.")
        cursor = ""
        seen_cursors: set[str] = set()
        total_bytes = 0
        while True:
            listing = await self._report_service.list_dossiers(cursor=cursor)
            _record_report_call("list_dossiers", {"cursor": cursor}, listing.as_dict())
            for dossier in listing.dossiers:
                label = re.sub(r"([\\`*_{}\[\]()<>#!|])", r"\\\1", listing.display_label(dossier))
                label = " ".join(label.splitlines())
                line = f"- {label} — `/resume {dossier['dossier_id']}`"
                total_bytes += len(line.encode("utf-8"))
                if total_bytes > self._existing_reports_budget_bytes:
                    raise MiddlewareFailure(
                        "The authorized dossier listing exceeds the context budget."
                    )
                lines.append(line)
            cursor = listing.next_cursor
            if not cursor:
                break
            if cursor in seen_cursors:
                raise MiddlewareFailure("The authorized dossier listing could not be completed.")
            seen_cursors.add(cursor)
        if len(lines) == 1:
            return "Aucun dossier autorisé disponible. `/new` démarre une nouvelle étude."
        return "\n".join(lines)

    async def _reread_existing_reports(self, session_key: str, dossier_id: str) -> Message:
        if self._report_service is None:
            raise MiddlewareFailure(
                "Resume with dossier id requires report-service reread support, "
                "but no service is configured."
            )
        try:
            listing = await self._report_service.list_reports(dossier_id)
            _record_report_call("list_reports", {"dossier_id": dossier_id}, listing.as_dict())
        except Exception as exc:  # noqa: BLE001
            raise MiddlewareFailure(
                f"Failed to reread existing reports: list_reports({dossier_id}) failed."
            ) from exc

        paths = [report.relative_path for report in listing.reports]
        self._guard.record_list_reports(session_key, dossier_id, paths)

        total_bytes = 0
        read_reports: list[tuple[str, str]] = []
        for path in paths:
            try:
                report = await self._report_service.read_report(dossier_id, path)
                _record_report_call(
                    "read_report",
                    {"dossier_id": dossier_id, "relative_path": path},
                    report.as_dict(),
                )
            except Exception as exc:  # noqa: BLE001
                raise MiddlewareFailure(
                    f"Failed to reread existing reports: read_report({dossier_id}, {path}) failed."
                ) from exc
            self._guard.record_read_report(session_key, dossier_id, path)
            total_bytes += len(report.content.encode("utf-8"))
            if total_bytes > self._existing_reports_budget_bytes:
                raise MiddlewareFailure(
                    "Failed to reread existing reports: content budget exceeded; "
                    "truncation is not allowed."
                )
            read_reports.append((path, report.content))
        return _existing_reports_context(dossier_id, read_reports)

    async def process(
        self, context: AgentContext, call_next: Callable[[], Awaitable[None]]
    ) -> None:
        session_key, ephemeral = _session_key(context)
        if session_key is None:
            raise MiddlewareFailure("Study workflow session scope could not be established.")
        interaction = _INTERACTION.get()
        # Full AG-UI history can still contain the original /new on a tool-only turn.
        text = "" if interaction and interaction.frontend_answer else _last_user_text(context)
        try:
            decision = self._guard.resolve(session_key, text)
            if (
                interaction is not None
                and interaction.prompt_enabled
                and (
                    not decision.resolved or (decision.mode == "resume" and not decision.dossier_id)
                )
            ):
                interaction.prompt = "choice" if not decision.resolved else "dossier"
                # Until a choice is submitted, a cancelled form must leave no active study.
                self._guard.forget(session_key)
            pending_text = PENDING_STUDY_QUESTION
            if decision.resolved and decision.mode == "resume":
                if decision.dossier_id:
                    self._guard.authorize_dossier_selection(session_key, decision.dossier_id)
                    context.messages.append(
                        await self._reread_existing_reports(session_key, decision.dossier_id)
                    )
                elif interaction is None or not interaction.prompt_enabled:
                    pending_text = await self._selection_prompt()
        except BaseException:
            if ephemeral:
                self._guard.forget(session_key)
            raise
        if not decision.resolved or (decision.mode == "resume" and not decision.dossier_id):
            response_id = str(uuid4())
            if not context.stream:
                context.result = _pending_response(response_id, pending_text)
                if ephemeral:
                    self._guard.forget(session_key)
                return

            async def updates():
                token = _ACTIVE_WORKFLOW.set(_ActiveWorkflow(self._guard, session_key))
                try:
                    if interaction is not None:
                        for update in interaction.report_updates:
                            yield update
                    yield AgentResponseUpdate(
                        role="assistant",
                        message_id=response_id,
                        contents=[Content.from_text(pending_text)],
                    )
                finally:
                    _ACTIVE_WORKFLOW.reset(token)
                    if ephemeral:
                        self._guard.forget(session_key)

            async def finalizer(_updates):
                return _pending_response(response_id, pending_text)

            context.result = ResponseStream(updates(), finalizer=finalizer)
            return

        token = _ACTIVE_WORKFLOW.set(_ActiveWorkflow(self._guard, session_key))
        try:
            await call_next()
        except BaseException:
            if ephemeral:
                self._guard.forget(session_key)
            raise
        finally:
            _ACTIVE_WORKFLOW.reset(token)

        if not context.stream:
            if ephemeral:
                self._guard.forget(session_key)
            return
        source = context.result
        if not isinstance(source, ResponseStream):
            if ephemeral:
                self._guard.forget(session_key)
            return

        async def updates():
            stream_token = _ACTIVE_WORKFLOW.set(_ActiveWorkflow(self._guard, session_key))
            try:
                async with source:
                    if interaction is not None:
                        for update in interaction.report_updates:
                            yield update
                    async for update in source:
                        yield update
            finally:
                _ACTIVE_WORKFLOW.reset(stream_token)
                if ephemeral:
                    self._guard.forget(session_key)

        async def finalizer(_updates):
            stream_token = _ACTIVE_WORKFLOW.set(_ActiveWorkflow(self._guard, session_key))
            try:
                return await source.get_final_response()
            finally:
                _ACTIVE_WORKFLOW.reset(stream_token)

        context.result = ResponseStream(updates(), finalizer=finalizer)


def study_workflow_middleware(
    guard: StudyWorkflowGuard | None = None,
    *,
    report_service: ReportService | None = None,
) -> StudyWorkflowMiddleware:
    return StudyWorkflowMiddleware(guard, report_service=report_service)
